"""Direct whole-TTS AI fact verification with 2-pass adversarial critic, live URL validation, and evidence-calibrated confidence.

Zero DuckDuckGo, zero Wikipedia, zero noisy pre-search RAG scraping.
Pipeline:
  1. Stage 1 (Primary): Whole TTS transcript -> Gemini (model fallback chain) -> OpenAI fallback -> Groq fallback.
  2. Stage 2 (Critic): Independent skeptical auditor pass reviews Stage 1 against the raw transcript to catch misinterpretations, wrong corrections, invented URLs, or overconfidence.
  3. Stage 3 (Guardrails): Blocklist filter (no Wiki/DDG), live HTTP reachability validation on every cited URL, and deterministic confidence capping based on real verified evidence.
"""

from __future__ import annotations

import json
import re
import time
import uuid
from datetime import datetime, timezone
from typing import Optional

import requests

from app.config import (
    GEMINI_API_KEY,
    GEMINI_CRITIC_MODEL,
    GEMINI_ENABLE_GOOGLE_SEARCH,
    GEMINI_FALLBACK_MODELS,
    GEMINI_MODEL,
    GROQ_API_KEY,
    OPENAI_API_KEY,
    OPENAI_MODEL,
    SRS_DISCLAIMER,
    get_active_ai_provider,
)
from app.database import log_api_usage
from app.models import (
    ClaimResult,
    CorrectionItem,
    EvidenceStrength,
    SeverityLevel,
    SourceItem,
    StatementType,
    TrendingCorrelation,
    VerdictType,
)
from app.services.search_rag import (
    classify_domain_credibility,
    is_disallowed_domain,
    validate_source_urls,
)

CATEGORY_KEYWORDS = {
    "Health": ("health", "cure", "weight", "thyroid", "diet", "vitamin", "doctor", "cancer", "sleep", "gym", "protein", "creatine", "diabetes", "medicine", "vaccine"),
    "Finance": ("money", "stock", "crypto", "upi", "rbi", "tax", "loan", "bank", "invest", "income", "crore", "rich", "npci", "fee", "economy", "inflation"),
    "Tech": ("ai", "iphone", "android", "chatgpt", "hack", "app", "google", "meta", "cyber", "battery", "wifi", "quantum", "cpu", "processor", "intel", "lga", "chip", "socket"),
    "Science": ("space", "nasa", "isro", "climate", "earth", "physics", "quantum", "planet", "dna", "moon", "sun", "plane", "voyager", "radar", "jet", "aircraft"),
    "Policy & News": ("govt", "government", "law", "bill", "election", "ministry", "supreme court", "ban", "rule", "parliament", "pentagon", "bhutan", "india", "asia", "country"),
}

HYPE_MYTH_PATTERNS = (
    "cures in",
    "cures cancer",
    "cure cancer",
    "100% guaranteed",
    "overnight",
    "doctors hate",
    "secret trick",
    "never told you",
    "instant weight loss",
    "free money",
    "guaranteed return",
    "banned tomorrow",
    "melts belly fat",
    "miracle",
)

PARTIAL_CAVEAT_PATTERNS = (
    "always",
    "never",
    "every",
    "everyone",
    "all you need",
    "completely",
    "eliminates",
    "doubles",
    "triples",
)

OPINION_PATTERNS = (
    "i think",
    "i believe",
    "in my opinion",
    "personally",
    "feels like",
    "best movie",
    "amazing",
    "worst ever",
    "overrated",
    "underrated",
)

PREDICTION_PATTERNS = (
    "will replace",
    "will happen",
    "by 202",
    "by 203",
    "in the future",
    "next decade",
    "soon be dead",
    "predict",
    "going to crash",
    "going to replace",
)

CRITICAL_HARM_KEYWORDS = ("cures cancer", "cure cancer", "stop taking insulin", "drink bleach", "vaccine kills", "emergency")

VERDICT_BADGES: dict[VerdictType, str] = {
    "Correct": "NO CAP — Correct",
    "Partially Correct": "HALF-BAKED — Partially Correct",
    "Incorrect": "CAP — Incorrect",
    "Unverified": "UNVERIFIED — Insufficient Evidence",
}

VALID_STATEMENT_TYPES = {"FACTUAL CLAIM", "FACT", "OPINION", "PREDICTION"}
VALID_SEVERITIES = {"Low", "Medium", "High", "Critical"}
VALID_EVIDENCE_LEVELS = {"strong", "moderate", "weak", "none"}


def detect_category(text: str) -> str:
    """Infer primary content category from keywords."""
    lowered = text.lower()
    best_cat = "General & Viral"
    best_hits = 0
    for cat, keywords in CATEGORY_KEYWORDS.items():
        hits = sum(1 for kw in keywords if kw in lowered)
        if hits > best_hits:
            best_hits = hits
            best_cat = cat
    return best_cat


def _compute_evidence_strength(confidence: int, sources: list[dict | SourceItem], evidence_level: str = "moderate") -> EvidenceStrength:
    has_tier1 = any((s.get("tier") if isinstance(s, dict) else s.tier) == 1 for s in sources)
    n_src = len(sources)
    if confidence >= 85 and n_src >= 2 and (has_tier1 or n_src >= 3):
        return "High"
    if confidence >= 70 and n_src >= 1:
        return "Medium-High"
    if confidence >= 52 and (n_src >= 1 or evidence_level == "strong"):
        return "Medium"
    return "Low"


def _calibrate_confidence(
    raw_confidence: int,
    verdict: VerdictType,
    sources: list[SourceItem],
    evidence_level: str,
    evidence_points: list[str],
) -> int:
    """Cap AI confidence deterministically based on live verified evidence volume and quality."""
    lvl = (evidence_level or "moderate").lower().strip()
    if lvl not in VALID_EVIDENCE_LEVELS:
        lvl = "moderate"

    n_src = len(sources)
    has_tier1 = any(s.tier == 1 for s in sources)
    has_tier2 = any(s.tier == 2 for s in sources)

    if lvl == "none":
        cap = 38
    elif n_src == 0:
        cap = {"weak": 44, "moderate": 58, "strong": 70}.get(lvl, 52)
    elif n_src == 1:
        if lvl == "weak":
            cap = 58
        elif has_tier1 or has_tier2:
            cap = 78
        else:
            cap = 64
    elif n_src == 2:
        if lvl == "weak":
            cap = 64
        elif has_tier1 or has_tier2:
            cap = 88
        else:
            cap = 74
    else:
        if lvl == "weak":
            cap = 70
        elif has_tier1:
            cap = 95
        elif has_tier2:
            cap = 90
        else:
            cap = 78

    if verdict == "Unverified":
        cap = min(cap, 55)

    adjusted = min(int(raw_confidence), cap)
    if not evidence_points and n_src == 0:
        adjusted = min(adjusted, 40)
    elif not evidence_points:
        adjusted -= 10

    return max(20, min(95, adjusted))


def _detect_severity(text: str, category: str, verdict: VerdictType) -> SeverityLevel:
    lowered = text.lower()
    if verdict in {"Correct", "Unverified"}:
        return "Low"
    if any(k in lowered for k in CRITICAL_HARM_KEYWORDS):
        return "Critical"
    if category in {"Health", "Finance", "Policy & News"}:
        return "High" if verdict == "Incorrect" else "Medium"
    return "Medium" if verdict == "Incorrect" else "Low"


def _detect_statement_type(sentence: str) -> StatementType:
    lowered = sentence.lower()
    if any(p in lowered for p in PREDICTION_PATTERNS):
        return "PREDICTION"
    if any(p in lowered for p in OPINION_PATTERNS):
        return "OPINION"
    if re.search(r"\b(\d+%|\d{4}|₹\d+|\$\d+|million|billion|study|confirmed)\b", lowered):
        return "FACTUAL CLAIM"
    return "FACTUAL CLAIM"


def _extract_entities(text: str) -> list[str]:
    """Extract capitalized entities, acronyms, numbers, and percentages."""
    entities: list[str] = []
    for match in re.findall(r"\b(?:[A-Z][a-zA-Z0-9]+(?:\s+[A-Z][a-zA-Z0-9]+){0,2}|[A-Z]{2,6})\b", text):
        if match.lower() in {"the", "this", "that", "when", "why", "how", "stop", "warning", "secret", "drink", "what", "video"}:
            continue
        if match not in entities:
            entities.append(match)
    for num in re.findall(r"(?:\d+(?:\.\d+)?%|[₹$]\d[\d,]*|\b(?:19|20)\d{2}\b)", text):
        if num not in entities:
            entities.append(num)
    return entities[:8]


def _ts_to_seconds(ts_label: str) -> int:
    """Convert a M:SS or MM:SS timestamp label to total seconds for chronological sorting."""
    m = re.match(r"^\s*(\d{1,3}):(\d{2})", str(ts_label or ""))
    if not m:
        return 0
    return int(m.group(1)) * 60 + int(m.group(2))


def _parse_llm_json(raw: str) -> Optional[dict]:
    """Parse JSON from an LLM response, stripping markdown code fences or prose around the JSON object."""
    text = (raw or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        data = json.loads(text)
        return data if isinstance(data, dict) else None
    except Exception:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end > start:
            try:
                data = json.loads(text[start : end + 1])
                return data if isinstance(data, dict) else None
            except Exception:
                return None
        return None


def _extract_gemini_text(resp_json: dict) -> str:
    """Extract non-thought text parts from a Gemini generateContent response."""
    candidates = resp_json.get("candidates") or []
    if not candidates:
        return ""
    parts = (candidates[0].get("content") or {}).get("parts") or []
    texts = [
        p.get("text", "")
        for p in parts
        if isinstance(p, dict) and not p.get("thought") and isinstance(p.get("text"), str)
    ]
    return "".join(texts).strip()


def _extract_gemini_grounding_sources(resp_json: dict) -> list[SourceItem]:
    """Extract real verified source links from Gemini Google Search groundingMetadata if enabled."""
    sources: list[SourceItem] = []
    seen: set[str] = set()
    try:
        candidates = resp_json.get("candidates") or []
        if not candidates:
            return []
        meta = candidates[0].get("groundingMetadata") or {}
        for chunk in meta.get("groundingChunks") or []:
            web = chunk.get("web") or {}
            url = (web.get("uri") or "").strip()
            title = (web.get("title") or "").strip()
            if not url.startswith(("http://", "https://")) or url in seen:
                continue
            domain, tag, tier, is_blocked = classify_domain_credibility(url)
            if is_blocked or is_disallowed_domain(domain):
                continue
            seen.add(url)
            sources.append(
                SourceItem(
                    title=(title or domain)[:140],
                    url=url,
                    domain=domain,
                    snippet="Verified via Google Search grounding.",
                    credibility_tag=tag if tier <= 2 else "Google Search Verified",
                    tier=tier,
                )
            )
    except Exception:
        return []
    return sources


def build_timestamped_corrections(claims: list[dict], fallback_text: Optional[str] = None) -> list[dict]:
    """Build chronologically ordered, paragraph-by-paragraph corrections ONLY for inaccurate/incomplete claims."""
    ordered = sorted(claims, key=lambda c: _ts_to_seconds(c.get("timestamp_label", "")))
    items: list[dict] = []
    has_explicit_corr = any((c.get("correct_info") or "").strip() for c in ordered)

    for c in ordered:
        verdict = c.get("verdict", "Unverified")
        corr = (c.get("correct_info") or "").strip()
        if verdict in {"Incorrect", "Partially Correct"} or (verdict != "Correct" and corr):
            text = corr or ("" if (fallback_text and not has_explicit_corr) else (c.get("explanation") or "").strip())
            if not text:
                continue
            ts_raw = str(c.get("timestamp_label") or "").strip()
            items.append(
                CorrectionItem(
                    timestamp_label=ts_raw,
                    verdict=verdict if verdict in VERDICT_BADGES else "Partially Correct",
                    claim_text=str(c.get("claim_text") or "").strip(),
                    correction=text,
                ).model_dump()
            )
    if not items and fallback_text:
        for para in [p.strip() for p in re.split(r"\n{2,}", fallback_text) if p.strip()]:
            ts_m = re.match(r"^\[(\d{1,3}:\d{2})\]\s*(?:\(([^)]+)\)\s*)?(.*)$", para)
            ts = ts_m.group(1) if ts_m else ""
            v = ts_m.group(2) if (ts_m and ts_m.group(2) in VERDICT_BADGES) else "Partially Correct"
            body = ts_m.group(3) if ts_m else para
            items.append(
                CorrectionItem(
                    timestamp_label=ts,
                    verdict=v,
                    claim_text="",
                    correction=body,
                ).model_dump()
            )
    return items


def _extract_candidate_claims(text: str, title: str) -> list[tuple[str, str]]:
    """Group speech into cohesive paragraphs (used only by offline fallback)."""
    raw_paras = [p.strip() for p in re.split(r"\n{2,}", text) if p.strip()]
    if len(raw_paras) <= 1:
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text) if s.strip()]
        raw_paras = []
        buf: list[str] = []
        for s in sentences:
            buf.append(s)
            if len(" ".join(buf)) >= 320 or len(buf) >= 3:
                raw_paras.append(" ".join(buf))
                buf = []
        if buf:
            raw_paras.append(" ".join(buf))

    candidates: list[tuple[str, str]] = []
    seen: set[str] = set()
    last_sec = 0

    for idx, raw in enumerate(raw_paras):
        ts_match = re.search(r"\[(\d{1,3}:\d{2})\]", raw)
        if ts_match:
            ts_label = ts_match.group(1)
            last_sec = _ts_to_seconds(ts_label)
        else:
            est_sec = 0 if idx == 0 else max(last_sec + 25, idx * 25)
            last_sec = est_sec
            ts_label = f"{est_sec // 60}:{est_sec % 60:02d}"

        cleaned = re.sub(r"\[\d{1,3}:\d{2}\]", "", raw).strip()
        cleaned = re.sub(r"\s+", " ", cleaned)
        if len(cleaned) < 16 or cleaned.startswith(("http://", "https://", "#")):
            continue
        if len(cleaned) > 600:
            cleaned = cleaned[:597] + "..."
        if cleaned not in seen:
            seen.add(cleaned)
            candidates.append((ts_label, cleaned))
        if len(candidates) >= 5:
            break

    if not candidates:
        candidates.append(("0:00", title))
    return candidates


def _call_gemini_json(
    prompt: str,
    models: Optional[list[str]] = None,
    temperature: float = 0.1,
    endpoint_label: str = "llm:verify",
) -> tuple[Optional[dict], list[SourceItem], str]:
    """Call Gemini across working model fallback chain, logging every outbound API call."""
    if not GEMINI_API_KEY:
        return None, [], ""

    model_list = list(dict.fromkeys(models or GEMINI_FALLBACK_MODELS))
    for model in model_list:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={GEMINI_API_KEY}"

        # Optional Google Search grounding ONLY when explicitly enabled in .env (avoids 429 quota waste)
        if GEMINI_ENABLE_GOOGLE_SEARCH:
            t0 = time.perf_counter()
            try:
                resp = requests.post(
                    url,
                    json={
                        "contents": [{"parts": [{"text": prompt}]}],
                        "tools": [{"google_search": {}}],
                        "generationConfig": {"temperature": temperature},
                    },
                    timeout=45,
                )
                log_api_usage(endpoint_label, f"gemini:{model}:gsearch", resp.status_code, int((time.perf_counter() - t0) * 1000))
                if resp.status_code == 200:
                    payload = resp.json()
                    parsed = _parse_llm_json(_extract_gemini_text(payload))
                    if parsed:
                        return parsed, _extract_gemini_grounding_sources(payload), model
            except Exception:
                log_api_usage(endpoint_label, f"gemini:{model}:gsearch", 500, int((time.perf_counter() - t0) * 1000))

        t0 = time.perf_counter()
        try:
            resp = requests.post(
                url,
                json={
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {"responseMimeType": "application/json", "temperature": temperature},
                },
                timeout=45,
            )
            if resp.status_code == 200:
                parsed = _parse_llm_json(_extract_gemini_text(resp.json()))
                if parsed:
                    log_api_usage(endpoint_label, f"gemini:{model}", 200, int((time.perf_counter() - t0) * 1000))
                    return parsed, [], model
                log_api_usage(endpoint_label, f"gemini:{model}", 502, int((time.perf_counter() - t0) * 1000))
            elif resp.status_code in {401, 403}:
                log_api_usage(endpoint_label, f"gemini:{model}", resp.status_code, int((time.perf_counter() - t0) * 1000))
                # Invalid API key — no point trying other Gemini models
                return None, [], ""
            else:
                log_api_usage(endpoint_label, f"gemini:{model}", resp.status_code, int((time.perf_counter() - t0) * 1000))
        except Exception:
            log_api_usage(endpoint_label, f"gemini:{model}", 500, int((time.perf_counter() - t0) * 1000))
            continue

    return None, [], ""


def _call_gemini_grounded(prompt: str) -> tuple[Optional[dict], list[SourceItem]]:
    """Backward-compatible wrapper returning (parsed_json, grounding_sources)."""
    parsed, sources, _model = _call_gemini_json(prompt, endpoint_label="llm:verify")
    return parsed, sources


def _call_specific_llm_json(
    provider: str,
    prompt: str,
    temperature: float = 0.1,
    endpoint_label: str = "llm:verify",
) -> Optional[dict]:
    """Call a specific LLM provider ('gemini', 'openai', or 'groq'), log usage, and parse JSON."""
    if provider == "gemini":
        parsed, _sources, _model = _call_gemini_json(prompt, temperature=temperature, endpoint_label=endpoint_label)
        return parsed

    if provider in {"groq", "openai"}:
        api_key = GROQ_API_KEY if provider == "groq" else OPENAI_API_KEY
        if not api_key:
            return None
        endpoint = (
            "https://api.groq.com/openai/v1/chat/completions"
            if provider == "groq"
            else "https://api.openai.com/v1/chat/completions"
        )
        model = "llama-3.3-70b-versatile" if provider == "groq" else OPENAI_MODEL
        t0 = time.perf_counter()
        try:
            resp = requests.post(
                endpoint,
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json={
                    "model": model,
                    "response_format": {"type": "json_object"},
                    "temperature": temperature,
                    "messages": [
                        {
                            "role": "system",
                            "content": (
                                "You are FAXX, a strict, evidence-honest fact-checker. "
                                "Never invent URLs, never cite Wikipedia or DuckDuckGo, "
                                "and lower confidence whenever evidence is weak. Respond ONLY in valid JSON."
                            ),
                        },
                        {"role": "user", "content": prompt},
                    ],
                },
                timeout=40,
            )
            log_api_usage(endpoint_label, f"{provider}:{model}", resp.status_code, int((time.perf_counter() - t0) * 1000))
            if resp.status_code == 200:
                raw = resp.json()["choices"][0]["message"]["content"]
                return _parse_llm_json(raw)
        except Exception:
            log_api_usage(endpoint_label, f"{provider}:{model}", 500, int((time.perf_counter() - t0) * 1000))
            return None
    return None


def _build_primary_prompt(context: dict, category: str) -> str:
    """Stage 1 prompt: analyze the whole TTS transcript directly with strict anti-hallucination rules."""
    return (
        "You are FAXX, a rigorous, objective fact-checker.\n"
        "Read the ENTIRE speech/transcript below carefully before answering.\n\n"
        "STRICT ANTI-HALLUCINATION RULES:\n"
        "- Check ONLY verifiable claims actually spoken in the transcript. Do NOT invent or misinterpret claims.\n"
        "- IGNORE greetings, calls-to-action (e.g. 'subscribe', 'comment SECRET', 'follow for more'), hashtags, "
        "rhetorical questions without assertions, and disclaimers (e.g. '3D animation', 'scenes simplified').\n"
        "- For hypothetical 'What if...' scenarios, pure opinions, or future predictions, classify speculative parts as "
        "'Unverified' — do NOT invent corrections for hypothetical fiction.\n"
        "- Answer directly:\n"
        "  1. Is this information Correct, Incorrect, Partially Correct, or Unverified?\n"
        "  2. If Incorrect or Partially Correct, what is the exact correct news or verified factual information?\n"
        "  3. List every verifiable factual claim with its timestamp (using [M:SS] markers from the transcript; if none exist, estimate chronologically).\n"
        "  4. Provide concrete evidence_points (named official bodies, studies, regulations, dates, measurements) AND rate evidence_level ('strong' | 'moderate' | 'weak' | 'none').\n"
        "  5. Give an honest confidence_score (0-100). If evidence is weak or missing, LOWER confidence_score (e.g. 25-55).\n"
        "  6. Provide verified_sources ONLY for real, reputable URLs you are genuinely certain exist "
        "(prefer clean official portals like https://www.who.int/health-topics/..., https://www.rbi.org.in/, "
        "https://www.nasa.gov/, https://airandspace.si.edu/, https://www.intel.com/, https://www.faa.gov/ — "
        "DO NOT guess deep article slugs that may 404). NEVER cite wikipedia.org, wikimedia.org, or duckduckgo.com. "
        "If unsure of a URL, leave verified_sources or source_urls empty.\n\n"
        "Return ONLY valid JSON matching this schema:\n"
        "{\n"
        '  "overall_verdict": "Correct | Partially Correct | Incorrect | Unverified",\n'
        '  "confidence_score": 78,\n'
        '  "evidence_level": "strong | moderate | weak | none",\n'
        '  "context_score": 80,\n'
        '  "claim_severity": "Low | Medium | High | Critical",\n'
        '  "summary": "2-sentence crisp summary of what the video actually claims and the verdict",\n'
        '  "correct_information": "Verified factual correction ONLY if Incorrect or Partially Correct, else null",\n'
        '  "conflicting_sources_note": "string or null",\n'
        '  "entities": ["key entity 1", "key entity 2"],\n'
        '  "useful_insights": ["insight 1", "insight 2", "insight 3"],\n'
        '  "trending_correlations": [{"topic": "Specific relevant topic matching this video", "category": "...", "why_connected": "...", "why_trending": "...", "trend_score": 82}],\n'
        '  "verified_sources": [{"title": "Official source title", "url": "https://official-url"}],\n'
        '  "claims": [\n'
        '    {\n'
        '      "claim_text": "Exact verifiable claim spoken in the video (cohesive paragraph/statement)",\n'
        '      "timestamp_label": "0:12",\n'
        '      "statement_type": "FACTUAL CLAIM | FACT | OPINION | PREDICTION",\n'
        '      "verdict": "Correct | Partially Correct | Incorrect | Unverified",\n'
        '      "confidence": 78,\n'
        '      "evidence_level": "strong | moderate | weak | none",\n'
        '      "evidence_points": ["Specific verifiable fact/agency/date 1", "Specific evidence 2"],\n'
        '      "severity": "Low | Medium | High | Critical",\n'
        '      "context_score": 80,\n'
        '      "context_gap": "Missing nuance or caveat, or null",\n'
        '      "entities": ["..."],\n'
        '      "explanation": "Concise reasoning directly tied to this claim",\n'
        '      "correct_info": "Verified factual correction ONLY if Incorrect or Partially Correct, else null",\n'
        '      "source_urls": ["https://official-url"]\n'
        '    }\n'
        '  ]\n'
        "}\n\n"
        f"Category: {category}\n"
        f"Video Title: {context['title']}\n"
        f"Full Speech / Transcript:\n{context['combined_text'][:16000]}"
    )


def _build_critic_prompt(context: dict, draft: dict) -> str:
    """Stage 2 prompt: independent skeptical auditor checks Stage 1 for misinterpretations, hallucinations, and overconfidence."""
    return (
        "You are an independent, skeptical senior fact-check editor auditing a draft fact-check report.\n"
        "Compare the DRAFT REPORT carefully against the ORIGINAL TRANSCRIPT and your own verified knowledge.\n\n"
        "AUDIT CHECKLIST:\n"
        "1. Misinterpretation check: Did the draft twist what the speaker said, correct something NOT claimed, "
        "or treat a CTA ('comment SECRET'), disclaimer ('3D animation'), or rhetorical question as a factual claim? Remove or fix it.\n"
        "2. Accuracy check: Are every claim verdict, evidence_point, and correct_info factually accurate (dates, numbers, physics, medicine, institutions)? "
        "Fix any factual mistakes or drop unsupported corrections.\n"
        "3. Hypothetical/opinion check: If a claim is a 'What if...' scenario, opinion, or future prediction, mark it 'Unverified' (never 'Incorrect' unless a factual premise inside it is false).\n"
        "4. Evidence & confidence check: If evidence_points are weak, vague, or uncertain, LOWER `confidence` and `confidence_score` honestly and set `evidence_level` to 'weak' or 'none'.\n"
        "5. Source honesty check: Remove ANY URL that looks guessed, overly specific/likely to 404, or belongs to wikipedia.org, wikimedia.org, or duckduckgo.com. Keep only real, authoritative URLs.\n"
        "6. Set `correct_info` to null on any claim whose verdict is 'Correct' or 'Unverified'. Ensure every 'Incorrect' or 'Partially Correct' claim has a clear, accurate `correct_info`.\n"
        "7. Return the COMPLETE audited JSON in the exact same schema (plus an optional `critic_notes` string explaining briefly what you verified or tightened).\n\n"
        f"Video Title: {context['title']}\n"
        f"ORIGINAL TRANSCRIPT:\n{context['combined_text'][:12000]}\n\n"
        f"DRAFT REPORT JSON:\n{json.dumps(draft, ensure_ascii=False)[:14000]}"
    )


def _run_llm_pipeline(context: dict, category: str) -> Optional[dict]:
    """Direct whole-TTS verification: Stage 1 (Gemini -> OpenAI -> Groq) + Stage 2 Critic + Live URL validation + Confidence calibration."""
    verify_prompt = _build_primary_prompt(context, category)

    draft_data: Optional[dict] = None
    grounding_sources: list[SourceItem] = []
    used_provider = ""

    # Stage 1: Gemini first (with working model fallback chain)
    if GEMINI_API_KEY:
        draft_data, grounding_sources = _call_gemini_grounded(verify_prompt)
        if draft_data and draft_data.get("overall_verdict") in VERDICT_BADGES:
            used_provider = "gemini"
        else:
            draft_data = None

    # Fallback: OpenAI API (ChatGPT)
    if draft_data is None and OPENAI_API_KEY:
        draft_data = _call_specific_llm_json("openai", verify_prompt, endpoint_label="llm:verify")
        if draft_data and draft_data.get("overall_verdict") in VERDICT_BADGES:
            used_provider = "openai"
        else:
            draft_data = None

    # Tertiary fallback: Groq if configured
    if draft_data is None and GROQ_API_KEY:
        draft_data = _call_specific_llm_json("groq", verify_prompt, endpoint_label="llm:verify")
        if draft_data and draft_data.get("overall_verdict") in VERDICT_BADGES:
            used_provider = "groq"
        else:
            draft_data = None

    if not draft_data:
        return None

    # Stage 2: Independent Skeptic Critic Pass (audits Stage 1 for misinterpretation, wrong corrections & overconfidence)
    verdict_data = draft_data
    critic_prompt = _build_critic_prompt(context, draft_data)
    audited: Optional[dict] = None
    if used_provider == "gemini":
        critic_models = list(dict.fromkeys([GEMINI_CRITIC_MODEL, *GEMINI_FALLBACK_MODELS]))
        audited, critic_g_sources, _cm = _call_gemini_json(
            critic_prompt,
            models=critic_models,
            temperature=0.0,
            endpoint_label="llm:critic",
        )
        if critic_g_sources:
            grounding_sources.extend(critic_g_sources)
    elif used_provider in {"openai", "groq"}:
        audited = _call_specific_llm_json(used_provider, critic_prompt, temperature=0.0, endpoint_label="llm:critic")

    if audited and audited.get("overall_verdict") in VERDICT_BADGES and isinstance(audited.get("claims"), list):
        verdict_data = audited

    # Stage 3a: Collect candidate source URLs (strictly blocking Wikipedia, DuckDuckGo, and DB-blocked domains)
    candidate_sources: list[SourceItem] = []
    seen_urls: set[str] = set()

    def _add_candidate_url(url: str, title: str = "", snippet: str = "") -> None:
        clean_url = (url or "").strip().rstrip("/")
        if not clean_url.startswith(("http://", "https://")) or clean_url in seen_urls:
            return
        domain, tag, tier, is_blocked = classify_domain_credibility(clean_url)
        if is_blocked or is_disallowed_domain(domain):
            return
        seen_urls.add(clean_url)
        candidate_sources.append(
            SourceItem(
                title=(title or domain)[:140],
                url=clean_url,
                domain=domain,
                snippet=(snippet or "AI-cited reference source (URL reachability verified).")[:260],
                credibility_tag=tag,
                tier=tier,
            )
        )

    for src in grounding_sources:
        norm = src.url.rstrip("/")
        if norm not in seen_urls and not is_disallowed_domain(src.domain):
            seen_urls.add(norm)
            candidate_sources.append(src)

    for vs in verdict_data.get("verified_sources") or []:
        if isinstance(vs, dict):
            _add_candidate_url(str(vs.get("url") or ""), str(vs.get("title") or ""))

    for c in verdict_data.get("claims") or []:
        if isinstance(c, dict):
            for u in c.get("source_urls") or []:
                _add_candidate_url(str(u))

    # Stage 3b: Live HTTP reachability validation — drops dead/hallucinated 404 URLs
    live_sources, _dropped_urls = validate_source_urls(candidate_sources)
    # Deduplicate same-domain root URLs when a deeper live article URL from the same domain exists
    by_domain: dict[str, list[SourceItem]] = {}
    for s in live_sources:
        by_domain.setdefault(s.domain, []).append(s)
    all_sources: list[SourceItem] = []
    for dom, items in by_domain.items():
        has_deep = any(len(i.url.split("/", 3)) > 3 and i.url.split("/", 3)[3] for i in items)
        for i in items:
            is_root = len(i.url.split("/", 3)) <= 3 or not i.url.split("/", 3)[3]
            if has_deep and is_root:
                continue
            all_sources.append(i)
    all_sources.sort(key=lambda s: (s.tier, s.domain))
    valid_url_map = {s.url: s for s in all_sources}
    valid_url_norm_map = {s.url.rstrip("/"): s for s in all_sources}

    # Stage 3c: Normalize claims & calibrate confidence strictly by live verified evidence
    all_entities = [str(e).strip() for e in (verdict_data.get("entities") or []) if str(e).strip()][:8]
    overall_ev_level = str(verdict_data.get("evidence_level") or "moderate").lower().strip()
    if overall_ev_level not in VALID_EVIDENCE_LEVELS:
        overall_ev_level = "moderate"

    formatted_claims: list[dict] = []
    all_evidence_points: list[str] = []

    for idx, c in enumerate(verdict_data.get("claims") or []):
        if not isinstance(c, dict):
            continue
        v: VerdictType = c.get("verdict") if c.get("verdict") in VERDICT_BADGES else verdict_data["overall_verdict"]
        st: StatementType = c.get("statement_type") if c.get("statement_type") in VALID_STATEMENT_TYPES else "FACTUAL CLAIM"
        claim_text = str(c.get("claim_text") or "").strip()
        if not claim_text:
            continue
        sev: SeverityLevel = c.get("severity") if c.get("severity") in VALID_SEVERITIES else _detect_severity(claim_text, category, v)

        claim_sources = []
        seen_cs: set[str] = set()
        for raw_u in c.get("source_urls") or []:
            key = str(raw_u).strip().rstrip("/")
            src_obj = valid_url_map.get(str(raw_u).strip()) or valid_url_norm_map.get(key)
            if src_obj and src_obj.url not in seen_cs:
                seen_cs.add(src_obj.url)
                claim_sources.append(src_obj)
        ev_points = [str(p).strip() for p in (c.get("evidence_points") or []) if str(p).strip()][:4]
        all_evidence_points.extend(ev_points)

        c_ev_level = str(c.get("evidence_level") or overall_ev_level).lower().strip()
        if c_ev_level not in VALID_EVIDENCE_LEVELS:
            c_ev_level = overall_ev_level

        raw_c_conf = int(c.get("confidence", verdict_data.get("confidence_score", 60)))
        c_conf = _calibrate_confidence(raw_c_conf, v, claim_sources, c_ev_level, ev_points)

        explanation = str(c.get("explanation") or "").strip()
        if ev_points and all(ep[:24].lower() not in explanation.lower() for ep in ev_points[:1]):
            ev_line = "Evidence: " + " | ".join(ev_points[:3])
            explanation = f"{explanation}\n{ev_line}".strip() if explanation else ev_line

        correct_info = str(c.get("correct_info") or "").strip() or None
        if v in {"Correct", "Unverified"}:
            correct_info = None

        ents = [str(e).strip() for e in (c.get("entities") or []) if str(e).strip()][:6]
        for ent in ents:
            if ent not in all_entities:
                all_entities.append(ent)

        formatted_claims.append(
            ClaimResult(
                claim_text=claim_text,
                timestamp_label=str(c.get("timestamp_label") or "").strip(),
                statement_type=st,
                verdict=v,
                confidence=c_conf,
                severity=sev,
                context_score=min(100, max(10, int(c.get("context_score", verdict_data.get("context_score", 75))))),
                context_gap=c.get("context_gap"),
                entities=ents,
                explanation=explanation,
                correct_info=correct_info,
                sources=claim_sources,
            ).model_dump()
        )

    formatted_claims.sort(key=lambda c: _ts_to_seconds(c.get("timestamp_label", "")))

    overall_verdict: VerdictType = verdict_data["overall_verdict"]
    if formatted_claims and all(c["verdict"] == "Unverified" for c in formatted_claims) and overall_verdict != "Unverified":
        overall_verdict = "Unverified"

    raw_overall_conf = int(verdict_data.get("confidence_score", 65))
    confidence = _calibrate_confidence(raw_overall_conf, overall_verdict, all_sources, overall_ev_level, all_evidence_points)
    overall_sev = (
        verdict_data.get("claim_severity")
        if verdict_data.get("claim_severity") in VALID_SEVERITIES
        else _detect_severity(context["combined_text"], category, overall_verdict)
    )

    correlations = [
        TrendingCorrelation(
            topic=tc.get("topic", f"{category} Verification"),
            category=tc.get("category", category),
            why_connected=tc.get("why_connected", "Related to the claims in this video."),
            why_trending=tc.get("why_trending") or tc.get("why_connected", "Related topic."),
            trend_score=min(99, max(50, int(tc.get("trend_score", 80)))),
        ).model_dump()
        for tc in (verdict_data.get("trending_correlations") or [])[:3]
        if isinstance(tc, dict)
    ]

    top_corr = str(verdict_data.get("correct_information") or "").strip() or None
    if overall_verdict in {"Correct", "Unverified"} and not any(c.get("correct_info") for c in formatted_claims):
        top_corr = None

    corrections = build_timestamped_corrections(formatted_claims, top_corr)
    formatted_correct_info = (
        "\n\n".join(
            f"[{item['timestamp_label']}] ({item['verdict']}) {item['correction']}"
            if item.get("timestamp_label")
            else f"({item['verdict']}) {item['correction']}"
            for item in corrections
        )
        if corrections
        else top_corr
    )

    conflict_note = str(verdict_data.get("conflicting_sources_note") or "").strip() or None
    if not all_sources:
        low_ev_note = "No live external source URLs could be verified for this check; confidence has been lowered accordingly."
        conflict_note = f"{conflict_note} {low_ev_note}".strip() if conflict_note else low_ev_note

    return {
        "ai_mode": used_provider,
        "overall_verdict": overall_verdict,
        "confidence_score": confidence,
        "evidence_strength": _compute_evidence_strength(confidence, all_sources, overall_ev_level),
        "context_score": min(100, max(10, int(verdict_data.get("context_score", 75)))),
        "claim_severity": overall_sev,
        "summary": str(verdict_data.get("summary") or "").strip(),
        "correct_information": formatted_correct_info,
        "corrections": corrections,
        "conflicting_sources_note": conflict_note,
        "entities": all_entities[:8] or _extract_entities(context["combined_text"]),
        "useful_insights": [str(i).strip() for i in (verdict_data.get("useful_insights") or []) if str(i).strip()][:4],
        "trending_correlations": correlations,
        "claims": formatted_claims,
        "sources": [s.model_dump() for s in all_sources],
    }


def _run_grounded_fallback(context: dict, category: str) -> dict:
    """Honest offline fallback when AI APIs are unreachable or unconfigured (no Wikipedia, no DuckDuckGo, no RAG)."""
    combined = context["combined_text"]
    lowered = combined.lower()
    claims_pairs = _extract_candidate_claims(combined, context["title"])
    all_entities = _extract_entities(combined)

    claim_results: list[dict] = []
    hype_hits = [p for p in HYPE_MYTH_PATTERNS if p in lowered]

    for ts_label, c_text in claims_pairs:
        c_lower = c_text.lower()
        statement_type = _detect_statement_type(c_text)
        claim_entities = _extract_entities(c_text) or all_entities[:3]

        if statement_type in {"PREDICTION", "OPINION"} and not any(p in c_lower for p in HYPE_MYTH_PATTERNS):
            c_verdict: VerdictType = "Unverified"
            c_conf = 35
            c_ctx = 50
            c_gap = (
                "Future prediction cannot be proven true or false yet."
                if statement_type == "PREDICTION"
                else "Statement expresses a personal opinion rather than an empirically checkable fact."
            )
            explanation = (
                f"Classified as {statement_type}: sufficient verifiable evidence does not exist to confirm or refute this statement."
            )
            correct_info = None
        elif any(p in c_lower for p in HYPE_MYTH_PATTERNS) or hype_hits:
            c_verdict = "Incorrect"
            c_conf = 52
            c_ctx = 25
            c_gap = "Sensational miracle phrasing without clinical, scientific, or official backing (AI API unreachable for full citation check)."
            explanation = (
                "This statement uses sensational miracle-claim phrasing lacking peer-reviewed or official advisory backing."
            )
            correct_info = (
                "Rely on clinically, scientifically, or officially verified guidance rather than miracle or overnight-cure claims."
            )
        else:
            c_verdict = "Unverified"
            c_conf = 32
            c_ctx = 45
            c_gap = "AI verification APIs were unreachable, so no verified evidence could be retrieved."
            explanation = (
                "Unable to verify: Gemini and OpenAI APIs could not complete verification right now. "
                "Confidence is intentionally lowered due to missing evidence."
            )
            correct_info = None

        c_sev = _detect_severity(c_text, category, c_verdict)
        claim_results.append(
            ClaimResult(
                claim_text=c_text,
                timestamp_label=ts_label,
                statement_type=statement_type,
                verdict=c_verdict,
                confidence=c_conf,
                severity=c_sev,
                context_score=c_ctx,
                context_gap=c_gap,
                entities=claim_entities,
                explanation=explanation,
                correct_info=correct_info,
                sources=[],
            ).model_dump()
        )

    verdicts = [c["verdict"] for c in claim_results]
    if "Incorrect" in verdicts:
        overall: VerdictType = "Incorrect" if verdicts.count("Incorrect") >= len(verdicts) / 2 else "Partially Correct"
    else:
        overall = "Unverified"

    avg_ctx = round(sum(c["context_score"] for c in claim_results) / max(1, len(claim_results)))
    if overall == "Unverified":
        summary = (
            f"Unable to verify '{context['title']}' because no AI verification API returned a valid response. "
            "Confidence is lowered until verified evidence is available."
        )
        correct_information = None
        useful_insights = [
            "Check that GEMINI_API_KEY or OPENAI_API_KEY has active quota in the Admin Dashboard.",
            "Claims without verified sources are marked Unverified with low confidence instead of guessing.",
        ]
    else:
        summary = (
            f"This {context['platform']} video uses sensational {category} miracle phrasing that contradicts standard evidence-based guidance."
        )
        correct_information = (
            f"Verified {category} guidance relies on peer-reviewed research and official institutions rather than miracle or overnight claims."
        )
        useful_insights = [
            "Be cautious of claims promising instant cures, guaranteed returns, or overnight results.",
            "Re-run when Gemini/OpenAI API connectivity is restored for full evidence citations.",
        ]

    primary_entity = all_entities[0] if all_entities else context["title"][:42]
    correlations = [
        TrendingCorrelation(
            topic=f"{primary_entity} — Verification",
            category=category,
            why_connected=f"Directly relates to {primary_entity} discussed in this video.",
            why_trending="Pending live AI verification.",
            trend_score=65,
        ).model_dump()
    ]

    claim_results.sort(key=lambda c: _ts_to_seconds(c.get("timestamp_label", "")))
    corrections = build_timestamped_corrections(claim_results, correct_information)
    if corrections:
        correct_information = "\n\n".join(
            f"[{item['timestamp_label']}] ({item['verdict']}) {item['correction']}"
            if item.get("timestamp_label")
            else f"({item['verdict']}) {item['correction']}"
            for item in corrections
        )

    confidence = 48 if overall == "Incorrect" else 34
    overall_sev = _detect_severity(combined, category, overall)

    return {
        "ai_mode": "grounded-fallback",
        "overall_verdict": overall,
        "confidence_score": confidence,
        "evidence_strength": "Low",
        "context_score": avg_ctx,
        "claim_severity": overall_sev,
        "summary": summary,
        "correct_information": correct_information,
        "corrections": corrections,
        "conflicting_sources_note": "No live external evidence retrieved because AI verification APIs were unavailable.",
        "entities": all_entities,
        "useful_insights": useful_insights,
        "trending_correlations": correlations,
        "claims": claim_results,
        "sources": [],
    }


def analyze_video_fact_check(context: dict) -> dict:
    """Run full verification pipeline and return a VideoCheckResponse-ready dict."""
    category = detect_category(f"{context['title']} {context['combined_text']}")
    ai_mode = get_active_ai_provider()

    result = _run_llm_pipeline(context, category) if ai_mode != "grounded-fallback" else None
    if result is not None and result.get("ai_mode"):
        ai_mode = result["ai_mode"]
    elif result is None:
        ai_mode = "grounded-fallback"
        result = _run_grounded_fallback(context, category)

    overall_verdict: VerdictType = result["overall_verdict"]
    now = datetime.now(timezone.utc).isoformat()
    clean_transcript = re.sub(r"\[\d{1,3}:\d{2}\]\s*", "", context["combined_text"]).strip()
    excerpt = re.sub(r"[ \t]+", " ", clean_transcript)[:16000]

    return {
        "id": uuid.uuid4().hex[:10],
        "normalized_url": context["normalized_url"],
        "original_url": context["original_url"],
        "platform": context["platform"],
        "input_method": context.get("input_method", "url"),
        "title": context["title"],
        "creator": context["creator"],
        "thumbnail_url": context.get("thumbnail_url"),
        "duration_sec": context.get("duration_sec"),
        "category": category,
        "overall_verdict": overall_verdict,
        "verdict_badge": VERDICT_BADGES[overall_verdict],
        "confidence_score": result["confidence_score"],
        "evidence_strength": result["evidence_strength"],
        "context_score": result["context_score"],
        "claim_severity": result["claim_severity"],
        "summary": result["summary"],
        "useful_insights": result["useful_insights"],
        "correct_information": result.get("correct_information"),
        "corrections": result.get("corrections", []),
        "conflicting_sources_note": result.get("conflicting_sources_note"),
        "entities": result.get("entities", []),
        "trending_correlations": result["trending_correlations"],
        "claims": result["claims"],
        "sources": result["sources"],
        "transcript_excerpt": excerpt,
        "ai_mode": ai_mode,
        "check_count": 1,
        "dispute_count": 0,
        "flagged_for_review": False,
        "created_at": now,
        "last_checked_at": now,
        "disclaimer": SRS_DISCLAIMER,
        "cached": False,
    }
