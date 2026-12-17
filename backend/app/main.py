"""FastAPI entrypoint serving FAXX REST API, upload fallback, user history, and admin dashboard."""

from __future__ import annotations

import base64
import concurrent.futures
import hmac
import time
from contextlib import asynccontextmanager
from typing import Optional
from urllib.parse import unquote

import requests
from fastapi import FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware

from app.config import (
    ADMIN_PASSCODE,
    CORS_ORIGINS,
    GEMINI_API_KEY,
    GEMINI_CRITIC_MODEL,
    GEMINI_FALLBACK_MODELS,
    GEMINI_MODEL,
    GOOGLE_FACT_CHECK_API_KEY,
    GROQ_API_KEY,
    MAX_UPLOAD_MB,
    OPENAI_API_KEY,
    OPENAI_MODEL,
    SRS_DISCLAIMER,
    TAVILY_API_KEY,
    get_active_ai_provider,
)
from app.database import (
    delete_check,
    delete_trusted_source,
    get_admin_dashboard_data,
    get_check_by_id,
    get_check_by_normalized_url,
    get_last_api_status,
    get_trending_topics_summary,
    get_user_by_token,
    init_db,
    list_trending_checks,
    log_api_usage,
    login_user,
    record_dispute,
    register_user,
    resolve_dispute,
    save_check,
    update_admin_check,
    update_trending_topic,
    upsert_trusted_source,
)
from app.models import (
    AdminVerdictUpdate,
    DisputeRequest,
    DisputeResolveRequest,
    TrendingTopicUpdate,
    TrustedSourceCreate,
    UserLoginRequest,
    UserRegisterRequest,
    VideoCheckRequest,
    VideoCheckResponse,
)
from app.seed_data import seed_initial_data
from app.services.extractor import (
    extract_uploaded_video_context,
    extract_video_context,
    normalize_video_url,
)
from app.services.fact_checker import analyze_video_fact_check
from app.services.mongo_auth import is_mongo_auth_enabled


@asynccontextmanager
async def lifespan(_: FastAPI):
    """Initialize SQLite schema and seed initial trusted sources & trending fact-checks on startup."""
    init_db()
    seed_initial_data()
    yield


app = FastAPI(
    title="FAXX — AI Social Media Fact Verification & Insight System",
    description="Verify claims in YouTube, Instagram, TikTok, X, or uploaded videos with tiered RAG sources, timeline verdicts, and trend insights.",
    version="2.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _extract_user_id(authorization: Optional[str]) -> Optional[str]:
    if not authorization or not authorization.lower().startswith("bearer "):
        return None
    token = authorization.split(" ", 1)[1].strip()
    try:
        user = get_user_by_token(token)
    except Exception:
        return None
    return user["id"] if user else None


def _require_admin(x_admin_passcode: Optional[str]) -> None:
    if ADMIN_PASSCODE and not hmac.compare_digest((x_admin_passcode or "").strip(), ADMIN_PASSCODE):
        raise HTTPException(status_code=403, detail="Invalid or missing Admin Passcode.")


@app.get("/")
def api_root():
    """Return service metadata for root healthchecks."""
    return {
        "service": "FAXX API",
        "status": "ok",
        "health": "/api/health",
        "docs": "/docs",
    }


@app.get("/api/health")
def health_status():
    """Return runtime status, active AI mode, search providers, and ethical disclaimer."""
    return {
        "status": "ok",
        "ai_mode": get_active_ai_provider(),
        "search_providers": {
            "mode": "direct_ai_with_url_validation",
            "rag_enabled": False,
            "google_search_grounding": False,
            "wikipedia": False,
            "duckduckgo": False,
        },
        "max_upload_mb": MAX_UPLOAD_MB,
        "admin_protected": bool(ADMIN_PASSCODE),
        "auth_backend": "mongodb" if is_mongo_auth_enabled() else "sqlite",
        "disclaimer": SRS_DISCLAIMER,
    }


@app.get("/api/trending")
def get_trending(
    category: Optional[str] = Query(default=None),
    verdict: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None),
):
    """Return trending fact-checked videos and hot topic summaries for the homepage."""
    checks = list_trending_checks(category=category, verdict=verdict, search=search)
    topics = get_trending_topics_summary()
    return {
        "ai_mode": get_active_ai_provider(),
        "topics": topics,
        "checks": checks,
    }


@app.get("/api/checks/{check_id}", response_model=VideoCheckResponse)
def fetch_check(check_id: str):
    """Fetch a single fact-check report by ID."""
    report = get_check_by_id(check_id)
    if not report:
        raise HTTPException(status_code=404, detail="Fact-check report not found.")
    return report


@app.post("/api/check", response_model=VideoCheckResponse)
def create_or_get_check(
    payload: VideoCheckRequest,
    authorization: Optional[str] = Header(default=None),
):
    """Ingest a social video URL, extract claims, verify against tiered sources, and store result."""
    t0 = time.perf_counter()
    provider = get_active_ai_provider()
    user_id = _extract_user_id(authorization)

    try:
        normalized_url, _, _ = normalize_video_url(payload.url)
    except ValueError as exc:
        log_api_usage("/api/check", provider, 400, int((time.perf_counter() - t0) * 1000))
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if not payload.force_refresh and not payload.manual_transcript:
        cached = get_check_by_normalized_url(normalized_url)
        if cached and not (cached.get("ai_mode") == "grounded-fallback" and provider != "grounded-fallback"):
            log_api_usage("/api/check", "cache", 200, int((time.perf_counter() - t0) * 1000))
            return cached

    try:
        context = extract_video_context(payload.url, manual_transcript=payload.manual_transcript)
    except ValueError as exc:
        log_api_usage("/api/check", provider, 422, int((time.perf_counter() - t0) * 1000))
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    report = analyze_video_fact_check(context)
    saved = save_check(report, user_id=user_id)
    log_api_usage("/api/check", saved["ai_mode"], 200, int((time.perf_counter() - t0) * 1000))
    return saved


@app.post("/api/upload-video", response_model=VideoCheckResponse)
async def upload_and_check_video(
    request: Request,
    authorization: Optional[str] = Header(default=None),
    x_filename: Optional[str] = Header(default=None),
    x_title: Optional[str] = Header(default=None),
    x_manual_transcript: Optional[str] = Header(default=None),
):
    """Upload fallback: accept raw video/audio/caption bytes or JSON base64 and verify claims."""
    t0 = time.perf_counter()
    provider = get_active_ai_provider()
    user_id = _extract_user_id(authorization)

    content_type = (request.headers.get("content-type") or "").lower()
    if "application/json" in content_type:
        try:
            body = await request.json()
            filename = str(body.get("filename") or "uploaded_video.mp4")
            raw_b64 = str(body.get("content_base64") or "")
            raw_bytes = base64.b64decode(raw_b64) if raw_b64 else b""
            title_hint = body.get("title")
            manual_transcript = body.get("manual_transcript")
        except Exception as exc:
            log_api_usage("/api/upload-video", provider, 400, int((time.perf_counter() - t0) * 1000))
            raise HTTPException(status_code=400, detail="Invalid JSON upload payload.") from exc
    else:
        raw_bytes = await request.body()
        filename = unquote(x_filename or "uploaded_video.mp4")
        title_hint = unquote(x_title) if x_title else None
        manual_transcript = unquote(x_manual_transcript) if x_manual_transcript else None

    try:
        context = extract_uploaded_video_context(
            filename=filename,
            raw_bytes=raw_bytes,
            manual_transcript=manual_transcript,
            title_hint=title_hint,
        )
    except ValueError as exc:
        log_api_usage("/api/upload-video", provider, 422, int((time.perf_counter() - t0) * 1000))
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    report = analyze_video_fact_check(context)
    saved = save_check(report, user_id=user_id)
    log_api_usage("/api/upload-video", saved["ai_mode"], 200, int((time.perf_counter() - t0) * 1000))
    return saved


@app.post("/api/checks/{check_id}/dispute")
def dispute_check(check_id: str, payload: DisputeRequest):
    """Allow users to flag or dispute a fact-check verdict for admin review."""
    new_count = record_dispute(check_id, payload.reason.strip())
    if new_count is None:
        raise HTTPException(status_code=404, detail="Fact-check report not found.")
    return {"check_id": check_id, "dispute_count": new_count, "message": "Thanks—dispute logged for admin review."}


# --- User Accounts & Verification History ---


@app.post("/api/auth/register")
def api_register_user(payload: UserRegisterRequest):
    """Register a user account for persistent verification history."""
    try:
        return register_user(payload.name, payload.email, payload.password)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail=f"Authentication database unavailable: {exc}",
        ) from exc


@app.post("/api/auth/login")
def api_login_user(payload: UserLoginRequest):
    """Sign in and return a Bearer session token."""
    try:
        user = login_user(payload.email, payload.password)
    except Exception as exc:
        raise HTTPException(
            status_code=503,
            detail=f"Authentication database unavailable: {exc}",
        ) from exc
    if not user:
        raise HTTPException(status_code=401, detail="Invalid email or password.")
    return user


@app.get("/api/auth/me")
def api_auth_me(authorization: Optional[str] = Header(default=None)):
    """Return current authenticated user or guest status."""
    user_id = _extract_user_id(authorization)
    if not user_id:
        return {"authenticated": False, "user": None}
    token = authorization.split(" ", 1)[1].strip() if authorization else ""
    return {"authenticated": True, "user": get_user_by_token(token)}


@app.get("/api/history")
def api_user_history(authorization: Optional[str] = Header(default=None)):
    """Return user's verified videos (or recent platform checks if browsing as guest)."""
    user_id = _extract_user_id(authorization)
    checks = list_trending_checks(user_id=user_id, limit=20)
    return {"scoped_to_user": bool(user_id), "checks": checks}


# --- Admin Module (SRS Section 7.21) ---


def _mask_key(val: str) -> str:
    if not val:
        return "—"
    if len(val) <= 10:
        return "***"
    return f"{val[:6]}...{val[-4:]}"


def _probe_single_key(spec: tuple[str, str, str, str]) -> dict:
    env_name, label, key_val, purpose = spec
    if not key_val:
        return {
            "env_name": env_name,
            "label": label,
            "purpose": purpose,
            "configured": False,
            "status": "Not Found",
            "detail": "Not configured in .env",
            "masked": "—",
        }
    masked = _mask_key(key_val)
    try:
        if env_name == "GEMINI_API_KEY":
            r = requests.get(
                f"https://generativelanguage.googleapis.com/v1beta/models?key={key_val}",
                timeout=5,
            )
            if r.status_code == 200:
                available = {
                    (m.get("name") or "").replace("models/", "")
                    for m in (r.json().get("models") or [])
                    if "generateContent" in (m.get("supportedGenerationMethods") or [])
                }
                usable = [m for m in GEMINI_FALLBACK_MODELS if m in available]
                last_gem_status = get_last_api_status("gemini:")
                if not usable:
                    return {
                        "env_name": env_name,
                        "label": label,
                        "purpose": purpose,
                        "configured": True,
                        "status": "Not Working",
                        "detail": f"Configured model '{GEMINI_MODEL}' unavailable",
                        "masked": masked,
                    }
                if last_gem_status == 429:
                    return {
                        "env_name": env_name,
                        "label": label,
                        "purpose": purpose,
                        "configured": True,
                        "status": "Not Working",
                        "detail": "Last call hit quota/rate limit (HTTP 429)",
                        "masked": masked,
                    }
                return {
                    "env_name": env_name,
                    "label": label,
                    "purpose": purpose,
                    "configured": True,
                    "status": "Working",
                    "detail": f"Model ready: {usable[0]}",
                    "masked": masked,
                }
        elif env_name == "OPENAI_API_KEY":
            r = requests.get(
                "https://api.openai.com/v1/models",
                headers={"Authorization": f"Bearer {key_val}"},
                timeout=5,
            )
            if r.status_code == 200:
                last_oai_status = get_last_api_status("openai:")
                if last_oai_status == 429:
                    return {
                        "env_name": env_name,
                        "label": label,
                        "purpose": purpose,
                        "configured": True,
                        "status": "Not Working",
                        "detail": "Key valid, but last call returned HTTP 429 (quota/credits exhausted)",
                        "masked": masked,
                    }
                return {
                    "env_name": env_name,
                    "label": label,
                    "purpose": purpose,
                    "configured": True,
                    "status": "Working",
                    "detail": f"Key valid (model: {OPENAI_MODEL})",
                    "masked": masked,
                }
        elif env_name == "GROQ_API_KEY":
            r = requests.get(
                "https://api.groq.com/openai/v1/models",
                headers={"Authorization": f"Bearer {key_val}"},
                timeout=4,
            )
        elif env_name == "TAVILY_API_KEY":
            r = requests.post(
                "https://api.tavily.com/search",
                json={"api_key": key_val, "query": "test", "max_results": 1},
                timeout=4,
            )
        elif env_name == "GOOGLE_FACT_CHECK_API_KEY":
            r = requests.get(
                f"https://factchecktools.googleapis.com/v1alpha1/claims:search?query=test&pageSize=1&key={key_val}",
                timeout=4,
            )
        else:
            return {
                "env_name": env_name,
                "label": label,
                "purpose": purpose,
                "configured": True,
                "status": "Working",
                "detail": "Configured",
                "masked": masked,
            }

        if r.status_code == 200:
            return {
                "env_name": env_name,
                "label": label,
                "purpose": purpose,
                "configured": True,
                "status": "Working",
                "detail": "Valid & reachable",
                "masked": masked,
            }
        return {
            "env_name": env_name,
            "label": label,
            "purpose": purpose,
            "configured": True,
            "status": "Not Working",
            "detail": f"API returned HTTP {r.status_code}",
            "masked": masked,
        }
    except Exception as exc:
        return {
            "env_name": env_name,
            "label": label,
            "purpose": purpose,
            "configured": True,
            "status": "Not Working",
            "detail": f"Connection failed: {type(exc).__name__}",
            "masked": masked,
        }


def check_api_keys_status() -> list[dict]:
    """Check whether each configured API key is Working, Not Working, or Not Found."""
    specs = [
        (
            "GEMINI_API_KEY",
            "Google Gemini",
            GEMINI_API_KEY,
            f"Primary: 2-Pass Fact Verification ({GEMINI_MODEL} + Critic {GEMINI_CRITIC_MODEL}), Correction Engine & Multimodal STT",
        ),
        (
            "OPENAI_API_KEY",
            "OpenAI (ChatGPT & Whisper)",
            OPENAI_API_KEY,
            f"Fallback: Fact Verification ({OPENAI_MODEL}), Correction Engine & Whisper STT (when Gemini fails)",
        ),
        (
            "GROQ_API_KEY",
            "Groq",
            GROQ_API_KEY,
            "Tertiary Backup LLM for Fact Verification & Correction (when Gemini/OpenAI are unavailable)",
        ),
        (
            "TAVILY_API_KEY",
            "Tavily Search",
            TAVILY_API_KEY,
            "Optional (currently skipped — direct AI-only verification enabled to avoid noisy RAG)",
        ),
        (
            "GOOGLE_FACT_CHECK_API_KEY",
            "Google Fact Check",
            GOOGLE_FACT_CHECK_API_KEY,
            "Optional (currently skipped — direct AI-only verification enabled to avoid noisy RAG)",
        ),
    ]
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
        return list(pool.map(_probe_single_key, specs))


def build_api_role_mapping(keys_status: list[dict]) -> list[dict]:
    """Return a feature-by-feature map showing which API is actively working for each task."""
    status_by_env = {k["env_name"]: k["status"] for k in keys_status}
    is_up = lambda env: status_by_env.get(env) == "Working"

    # Speech-to-Text (matches extractor.py order: Gemini -> OpenAI Whisper -> Chunked SpeechRecognition)
    if is_up("GEMINI_API_KEY"):
        stt_active = f"Google Gemini Multimodal ({GEMINI_MODEL})"
        stt_state = "Working"
    elif is_up("OPENAI_API_KEY"):
        stt_active = "OpenAI Whisper API (OPENAI_API_KEY)"
        stt_state = "Working"
    else:
        stt_active = "Chunked Google SpeechRecognition (25s chunks)"
        stt_state = "Fallback"

    # Fact Verification & Correction Engine (Gemini primary -> OpenAI fallback)
    if is_up("GEMINI_API_KEY") and is_up("OPENAI_API_KEY"):
        ai_active = "Google Gemini (Primary) → ChatGPT / OpenAI (Fallback)"
        ai_state = "Working"
    elif is_up("GEMINI_API_KEY"):
        ai_active = f"Google Gemini ({GEMINI_MODEL} + Critic {GEMINI_CRITIC_MODEL})"
        ai_state = "Working"
    elif is_up("OPENAI_API_KEY"):
        ai_active = f"ChatGPT / OpenAI ({OPENAI_MODEL})"
        ai_state = "Working"
    elif is_up("GROQ_API_KEY"):
        ai_active = "Groq Llama-3.3-70B (GROQ_API_KEY)"
        ai_state = "Working"
    else:
        ai_active = "Offline Unverified Fallback (no Wiki / no DDG)"
        ai_state = "Fallback"

    return [
        {
            "feature": "Speech-to-Text (Video & Audio)",
            "active_api": stt_active,
            "fallback_chain": f"Gemini ({GEMINI_MODEL} → 3.5-transcribe) → OpenAI Whisper → Chunked SpeechRecognition",
            "status": stt_state,
        },
        {
            "feature": "Whole-Speech Verification (Pass 1)",
            "active_api": ai_active,
            "fallback_chain": f"Gemini ({GEMINI_MODEL}) → OpenAI ({OPENAI_MODEL}) → Groq → Offline Fallback",
            "status": ai_state,
        },
        {
            "feature": "Anti-Hallucination Critic Audit (Pass 2)",
            "active_api": f"Gemini Critic ({GEMINI_CRITIC_MODEL})" if is_up("GEMINI_API_KEY") else ai_active,
            "fallback_chain": f"Gemini ({GEMINI_CRITIC_MODEL} → fallback chain) → OpenAI ({OPENAI_MODEL})",
            "status": ai_state,
        },
        {
            "feature": "Source URL & Evidence Calibration",
            "active_api": "Live HTTP URL Check + Confidence Capper (No RAG / No Wiki / No DDG)",
            "fallback_chain": "Filters Wikipedia/DuckDuckGo → Drops 404/dead links → Lowers confidence if evidence is weak",
            "status": "Working",
        },
        {
            "feature": "User Accounts & Auth",
            "active_api": "MongoDB Atlas" if is_mongo_auth_enabled() else "Local SQLite",
            "fallback_chain": "MongoDB (MONGODB_URI) → SQLite",
            "status": "Working",
        },
    ]


@app.get("/api/admin/dashboard")
def api_admin_dashboard(x_admin_passcode: Optional[str] = Header(default=None)):
    """Return system stats, analysed videos, disputes, trusted sources, trending topics, and API usage."""
    _require_admin(x_admin_passcode)
    data = get_admin_dashboard_data()
    data["ai_mode"] = get_active_ai_provider()
    data["admin_protected"] = bool(ADMIN_PASSCODE)
    keys_status = check_api_keys_status()
    data["api_keys_status"] = keys_status
    data["api_role_mapping"] = build_api_role_mapping(keys_status)
    return data


@app.patch("/api/admin/checks/{check_id}", response_model=VideoCheckResponse)
def api_admin_update_check(
    check_id: str,
    payload: AdminVerdictUpdate,
    x_admin_passcode: Optional[str] = Header(default=None),
):
    """Admin override for verdict or review flag."""
    _require_admin(x_admin_passcode)
    updated = update_admin_check(check_id, payload.overall_verdict, payload.flagged_for_review)
    if not updated:
        raise HTTPException(status_code=404, detail="Check not found.")
    return updated


@app.delete("/api/admin/checks/{check_id}")
def api_admin_delete_check(
    check_id: str,
    x_admin_passcode: Optional[str] = Header(default=None),
):
    """Remove inappropriate or spam content."""
    _require_admin(x_admin_passcode)
    if not delete_check(check_id):
        raise HTTPException(status_code=404, detail="Check not found.")
    return {"deleted": True, "check_id": check_id}


@app.post("/api/admin/disputes/{dispute_id}/resolve")
def api_admin_resolve_dispute(
    dispute_id: int,
    payload: DisputeResolveRequest,
    x_admin_passcode: Optional[str] = Header(default=None),
):
    """Resolve or dismiss a user dispute report."""
    _require_admin(x_admin_passcode)
    updated = resolve_dispute(dispute_id, payload.status, payload.admin_note)
    if not updated:
        raise HTTPException(status_code=404, detail="Dispute not found.")
    return updated


@app.post("/api/admin/sources")
def api_admin_add_source(
    payload: TrustedSourceCreate,
    x_admin_passcode: Optional[str] = Header(default=None),
):
    """Add or update a Tier 1/2/3 trusted or blocked domain."""
    _require_admin(x_admin_passcode)
    return upsert_trusted_source(
        payload.domain,
        payload.name,
        payload.tier,
        payload.source_type,
        payload.status,
        added_by="admin",
    )


@app.delete("/api/admin/sources/{source_id}")
def api_admin_delete_source(
    source_id: int,
    x_admin_passcode: Optional[str] = Header(default=None),
):
    """Delete a trusted or blocked source rule."""
    _require_admin(x_admin_passcode)
    if not delete_trusted_source(source_id):
        raise HTTPException(status_code=404, detail="Source rule not found.")
    return {"deleted": True, "source_id": source_id}


@app.patch("/api/admin/topics/{topic_id}")
def api_admin_update_topic(
    topic_id: int,
    payload: TrendingTopicUpdate,
    x_admin_passcode: Optional[str] = Header(default=None),
):
    """Pin, hide, boost, or annotate a trending topic."""
    _require_admin(x_admin_passcode)
    updated = update_trending_topic(
        topic_id,
        pinned=payload.pinned,
        hidden=payload.hidden,
        trend_score=payload.trend_score,
        why_trending=payload.why_trending,
    )
    if not updated:
        raise HTTPException(status_code=404, detail="Trending topic not found.")
    return updated
