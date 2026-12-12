"""AI claim extraction, opinion/prediction detection, tiered RAG verification, and SRS insight generation."""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone
from typing import Optional

import requests

from app.config import (
    GEMINI_API_KEY,
    GROQ_API_KEY,
    OPENAI_API_KEY,
    SRS_DISCLAIMER,
    get_active_ai_provider,
)
from app.models import (
    ClaimResult,
    EvidenceStrength,
    SeverityLevel,
    SourceItem,
    StatementType,
    TrendingCorrelation,
    VerdictType,
)
from app.services.search_rag import search_evidence

CATEGORY_KEYWORDS = {
    "Health": ("health", "cure", "weight", "thyroid", "diet", "vitamin", "doctor", "cancer", "sleep", "gym", "protein", "creatine", "diabetes"),
    "Finance": ("money", "stock", "crypto", "upi", "rbi", "tax", "loan", "bank", "invest", "income", "crore", "rich", "npci", "fee"),
    "Tech": ("ai", "iphone", "android", "chatgpt", "hack", "app", "google", "meta", "cyber", "battery", "wifi", "quantum", "cpu"),
    "Science": ("space", "nasa", "isro", "climate", "earth", "physics", "quantum", "planet", "dna", "moon", "sun"),
    "Policy & News": ("govt", "government", "law", "bill", "election", "ministry", "supreme court", "ban", "rule", "parliament"),
}

HYPE_MYTH_PATTERNS = (
    "cures in",
    "cures cancer",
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


def _compute_evidence_strength(confidence: int, sources: list[dict | SourceItem]) -> EvidenceStrength:
    has_tier1 = any((s.get("tier") if isinstance(s, dict) else s.tier) == 1 for s in sources)
    if confidence >= 88 and (has_tier1 or len(sources) >= 2):
        return "High"
    if confidence >= 75 and len(sources) >= 1:
        return "Medium-High"
    if confidence >= 60 and len(sources) >= 1:
        return "Medium"
    return "Low"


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
    # Multi-word capitalized terms or acronyms
    for match in re.findall(r"\b(?:[A-Z][a-zA-Z0-9]+(?:\s+[A-Z][a-zA-Z0-9]+){0,2}|[A-Z]{2,6})\b", text):
        if match.lower() in {"The", "This", "That", "When", "Why", "How", "Stop", "Warning", "Secret", "Drink"}:
            continue
        if match not in entities:
            entities.append(match)
    # Percentages, years, currency amounts
    for num in re.findall(r"(?:\d+(?:\.\d+)?%|[₹$]\d[\d,]*|\b(?:19|20)\d{2}\b)", text):
        if num not in entities:
            entities.append(num)
    return entities[:8]


def _extract_candidate_claims(text: str, title: str) -> list[tuple[str, str]]:
    """Split text into (timestamp_label, claim_text) tuples."""
    # Parse timestamp markers like [0:12] if present
    chunks = re.split(r"(?<=[.!?])\s+|\n+", text)
    candidates: list[tuple[str, str]] = []
    seen: set[str] = set()

    for idx, raw in enumerate(chunks):
        ts_match = re.search(r"\[(\d{1,2}:\d{2})\]", raw)
        ts_label = ts_match.group(1) if ts_match else f"0:{(idx + 1) * 12:02d}"
        cleaned = re.sub(r"\[\d{1,2}:\d{2}\]", "", raw).strip()
        cleaned = re.sub(r"\s+", " ", cleaned)
        if len(cleaned) < 16 or cleaned.startswith(("http://", "https://", "#")):
            continue
        if len(cleaned) > 220:
            cleaned = cleaned[:217] + "..."
        if cleaned not in seen:
            seen.add(cleaned)
            candidates.append((ts_label, cleaned))
        if len(candidates) >= 4:
            break

    if not candidates:
        candidates.append(("0:08", title))
    return candidates


def _call_llm_json(prompt: str) -> Optional[dict]:
    """Call the active LLM provider and parse a JSON object from its response."""
    provider = get_active_ai_provider()
    if provider == "grounded-fallback":
        return None

    try:
        if provider == "gemini":
            resp = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={GEMINI_API_KEY}",
                json={
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2},
                },
                timeout=25,
            )
            if resp.status_code == 200:
                raw = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
                return json.loads(raw)

        if provider in {"groq", "openai"}:
            endpoint = (
                "https://api.groq.com/openai/v1/chat/completions"
                if provider == "groq"
                else "https://api.openai.com/v1/chat/completions"
            )
            api_key = GROQ_API_KEY if provider == "groq" else OPENAI_API_KEY
            model = "llama-3.3-70b-versatile" if provider == "groq" else "gpt-4o-mini"
            resp = requests.post(
                endpoint,
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json={
                    "model": model,
                    "response_format": {"type": "json_object"},
                    "temperature": 0.2,
                    "messages": [
                        {
                            "role": "system",
                            "content": "You are FAXX, an objective, evidence-grounded fact-checker. Respond only in valid JSON.",
                        },
                        {"role": "user", "content": prompt},
                    ],
                },
                timeout=25,
            )
            if resp.status_code == 200:
                raw = resp.json()["choices"][0]["message"]["content"]
                return json.loads(raw)
    except Exception:
        return None
    return None


def _run_llm_pipeline(context: dict, category: str) -> Optional[dict]:
    """Use LLM + tiered RAG search results to verify claims without fabricating URLs."""
    extract_prompt = (
        "Extract 1 to 4 statements from this social video context. "
        "Classify each statement_type as FACTUAL CLAIM, FACT, OPINION, or PREDICTION, extract key entities, "
        "estimate timestamp_label (like 0:08 from [0:08] markers if present), and write a concise search_query. "
        "Return JSON:\n"
        '{"claims": [{"claim_text": "...", "timestamp_label": "0:08", "statement_type": "FACTUAL CLAIM | FACT | OPINION | PREDICTION", "entities": ["..."], "search_query": "..."}]}\n\n'
        f"Title: {context['title']}\nContent:\n{context['combined_text'][:3500]}"
    )
    extracted = _call_llm_json(extract_prompt)
    raw_claims = (extracted or {}).get("claims") or []
    if not raw_claims:
        return None

    evidence_bundles = []
    all_sources: list[SourceItem] = []
    seen_urls: set[str] = set()
    all_entities: list[str] = []

    for idx, item in enumerate(raw_claims[:4], start=1):
        claim_text = str(item.get("claim_text", "")).strip()
        query = str(item.get("search_query") or claim_text).strip()
        if not claim_text:
            continue
        entities = [str(e).strip() for e in (item.get("entities") or []) if str(e).strip()][:5]
        for ent in entities:
            if ent not in all_entities:
                all_entities.append(ent)

        sources = search_evidence(query, max_results=3)
        for src in sources:
            if src.url not in seen_urls:
                seen_urls.add(src.url)
                all_sources.append(src)
        evidence_bundles.append(
            {
                "index": idx,
                "claim_text": claim_text,
                "timestamp_label": str(item.get("timestamp_label") or f"0:{idx * 12:02d}"),
                "statement_type": str(item.get("statement_type") or "FACTUAL CLAIM"),
                "entities": entities,
                "evidence": [
                    {"title": s.title, "url": s.url, "tier": s.tier, "credibility": s.credibility_tag, "snippet": s.snippet}
                    for s in sources
                ],
            }
        )

    if not evidence_bundles:
        return None

    verify_prompt = (
        "Evaluate the video claims strictly using the retrieved evidence below. Do NOT invent any URLs. "
        "Assign overall_verdict as one of exactly: "
        '"Correct", "Partially Correct", "Incorrect", or "Unverified".\n'
        "- Use Unverified for predictions, opinions, or claims lacking sufficient reliable evidence.\n"
        "- Assign context_score (0-100: 100 = full context, <50 = missing critical caveats/conditions).\n"
        "- Assign claim_severity as Low, Medium, High, or Critical.\n"
        "- If overall_verdict is Correct: populate useful_insights (3 sharp insights) and correct_information as null.\n"
        "- If overall_verdict is Incorrect or Partially Correct: populate correct_information with verified facts.\n"
        "Return JSON matching:\n"
        "{\n"
        '  "overall_verdict": "Correct | Partially Correct | Incorrect | Unverified",\n'
        '  "confidence_score": 85,\n'
        '  "context_score": 80,\n'
        '  "claim_severity": "Low | Medium | High | Critical",\n'
        '  "summary": "2-sentence crisp summary",\n'
        '  "correct_information": "string or null",\n'
        '  "conflicting_sources_note": "string or null",\n'
        '  "useful_insights": ["insight 1", "insight 2", "insight 3"],\n'
        '  "trending_correlations": [{"topic": "...", "category": "...", "why_connected": "...", "why_trending": "...", "trend_score": 88}],\n'
        '  "claims": [{"claim_text": "...", "timestamp_label": "0:08", "statement_type": "FACTUAL CLAIM | FACT | OPINION | PREDICTION", "verdict": "Correct | Partially Correct | Incorrect | Unverified", "confidence": 85, "severity": "Low | Medium | High | Critical", "context_score": 80, "context_gap": "string or null", "entities": ["..."], "explanation": "...", "correct_info": "string or null", "source_urls": ["exact url from evidence"]}]\n'
        "}\n\n"
        f"Category: {category}\nVideo Title: {context['title']}\nEvidence:\n{json.dumps(evidence_bundles, ensure_ascii=False)}"
    )
    verdict_data = _call_llm_json(verify_prompt)
    if not verdict_data or verdict_data.get("overall_verdict") not in VERDICT_BADGES:
        return None

    valid_url_map = {s.url: s for s in all_sources}
    formatted_claims: list[dict] = []
    valid_types = {"FACTUAL CLAIM", "FACT", "OPINION", "PREDICTION"}
    valid_sev = {"Low", "Medium", "High", "Critical"}

    for idx, c in enumerate(verdict_data.get("claims", [])):
        v = c.get("verdict") if c.get("verdict") in VERDICT_BADGES else verdict_data["overall_verdict"]
        st = c.get("statement_type") if c.get("statement_type") in valid_types else "FACTUAL CLAIM"
        sev = c.get("severity") if c.get("severity") in valid_sev else _detect_severity(c.get("claim_text", ""), category, v)
        claim_sources = [valid_url_map[u].model_dump() for u in c.get("source_urls", []) if u in valid_url_map]
        if not claim_sources:
            claim_sources = [s.model_dump() for s in all_sources[:2]]
        ents = [str(e) for e in (c.get("entities") or [])][:6]
        formatted_claims.append(
            ClaimResult(
                claim_text=c.get("claim_text", context["title"]),
                timestamp_label=c.get("timestamp_label", f"0:{(idx + 1) * 12:02d}"),
                statement_type=st,
                verdict=v,
                confidence=min(98, max(35, int(c.get("confidence", verdict_data.get("confidence_score", 80))))),
                severity=sev,
                context_score=min(100, max(10, int(c.get("context_score", verdict_data.get("context_score", 80))))),
                context_gap=c.get("context_gap"),
                entities=ents,
                explanation=c.get("explanation", ""),
                correct_info=c.get("correct_info"),
                sources=[SourceItem(**s) for s in claim_sources],
            ).model_dump()
        )

    correlations = [
        TrendingCorrelation(
            topic=tc.get("topic", f"{category} Viral Claims"),
            category=tc.get("category", category),
            why_connected=tc.get("why_connected", "Related to ongoing viral discussions."),
            why_trending=tc.get("why_trending") or tc.get("why_connected", "High verification volume on FAXX."),
            trend_score=min(99, max(50, int(tc.get("trend_score", 82)))),
        ).model_dump()
        for tc in verdict_data.get("trending_correlations", [])[:3]
    ]

    overall_verdict: VerdictType = verdict_data["overall_verdict"]
    confidence = min(98, max(40, int(verdict_data.get("confidence_score", 82))))
    overall_sev = verdict_data.get("claim_severity") if verdict_data.get("claim_severity") in valid_sev else _detect_severity(context["combined_text"], category, overall_verdict)

    return {
        "overall_verdict": overall_verdict,
        "confidence_score": confidence,
        "evidence_strength": _compute_evidence_strength(confidence, all_sources),
        "context_score": min(100, max(10, int(verdict_data.get("context_score", 80)))),
        "claim_severity": overall_sev,
        "summary": verdict_data.get("summary", ""),
        "correct_information": verdict_data.get("correct_information"),
        "conflicting_sources_note": verdict_data.get("conflicting_sources_note"),
        "entities": all_entities or _extract_entities(context["combined_text"]),
        "useful_insights": verdict_data.get("useful_insights", [])[:4],
        "trending_correlations": correlations,
        "claims": formatted_claims,
        "sources": [s.model_dump() for s in all_sources],
    }


def _run_grounded_fallback(context: dict, category: str) -> dict:
    """Deterministic + live tiered Wikipedia/DuckDuckGo fallback when no LLM API key is configured."""
    combined = context["combined_text"]
    lowered = combined.lower()
    claims_pairs = _extract_candidate_claims(combined, context["title"])
    all_entities = _extract_entities(combined)

    all_sources: list[SourceItem] = []
    seen_urls: set[str] = set()
    claim_results: list[dict] = []

    hype_hits = [p for p in HYPE_MYTH_PATTERNS if p in lowered]
    caveat_hits = [p for p in PARTIAL_CAVEAT_PATTERNS if p in lowered]

    for ts_label, c_text in claims_pairs:
        query = re.sub(r"[^A-Za-z0-9\s]", " ", c_text).strip()
        query = " ".join(query.split()[:8]) or context["title"]
        sources = search_evidence(query, max_results=3)
        for s in sources:
            if s.url not in seen_urls:
                seen_urls.add(s.url)
                all_sources.append(s)

        c_lower = c_text.lower()
        statement_type = _detect_statement_type(c_text)
        claim_entities = _extract_entities(c_text) or all_entities[:3]

        if statement_type in {"PREDICTION", "OPINION"} and not (any(p in c_lower for p in HYPE_MYTH_PATTERNS)):
            c_verdict: VerdictType = "Unverified"
            c_conf = 62
            c_ctx = 55
            c_gap = (
                "Future prediction cannot be proven true or false yet."
                if statement_type == "PREDICTION"
                else "Statement expresses a personal opinion rather than an empirically checkable fact."
            )
            explanation = (
                f"Classified as {statement_type}: sufficient empirical evidence does not exist to prove or disprove this statement definitively."
            )
            correct_info = None
        elif any(p in c_lower for p in HYPE_MYTH_PATTERNS) or hype_hits:
            c_verdict = "Incorrect"
            c_conf = 90
            c_ctx = 25
            c_gap = "Sensational miracle phrasing omits clinical, regulatory, or scientific evidence."
            explanation = (
                "This statement uses sensational or miracle-claim phrasing without backing from peer-reviewed or official advisories."
            )
            correct_info = (
                sources[0].snippet
                if sources and sources[0].snippet
                else "Verified guidelines recommend relying on evidence-based, clinically or officially documented facts rather than overnight shortcuts."
            )
        elif any(p in c_lower for p in PARTIAL_CAVEAT_PATTERNS) or caveat_hits:
            c_verdict = "Partially Correct"
            c_conf = 82
            c_ctx = 48
            c_gap = "Absolute framing ('always', 'never', 'every') leaves out key conditions and exceptions."
            explanation = (
                "The claim touches on a real topic, but absolute framing leaves out important context and conditions."
            )
            correct_info = (
                sources[0].snippet
                if sources and sources[0].snippet
                else "Context matters: outcomes typically vary based on conditions, dosage, or official eligibility criteria."
            )
        elif sources:
            c_verdict = "Correct"
            c_conf = 86 if sources[0].tier <= 2 else 79
            c_ctx = 88
            c_gap = None
            explanation = (
                f"Retrieved Tier-{sources[0].tier} reference from {sources[0].domain} aligns with the core subject discussed in this clip."
            )
            correct_info = None
        else:
            c_verdict = "Unverified"
            c_conf = 52
            c_ctx = 50
            c_gap = "Insufficient external evidence retrieved to confirm or refute this claim."
            explanation = (
                "Unable to verify: no reliable matching external sources were retrieved automatically. "
                "Try adding an API key in .env or cross-checking primary official portals."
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
                sources=sources,
            ).model_dump()
        )

    verdicts = [c["verdict"] for c in claim_results]
    if "Incorrect" in verdicts:
        overall: VerdictType = "Incorrect" if verdicts.count("Incorrect") >= len(verdicts) / 2 else "Partially Correct"
    elif "Partially Correct" in verdicts:
        overall = "Partially Correct"
    elif all(v == "Unverified" for v in verdicts):
        overall = "Unverified"
    elif "Unverified" in verdicts and "Correct" in verdicts:
        overall = "Partially Correct"
    else:
        overall = "Correct"

    avg_ctx = round(sum(c["context_score"] for c in claim_results) / max(1, len(claim_results)))
    conflicting_note = None
    if len(set(verdicts)) > 1:
        conflicting_note = (
            "Individual claims in this video received mixed verdicts across timestamps; review the Claim-Level Timeline below."
        )

    if overall == "Correct":
        summary = (
            f"The primary claims in '{context['title']}' align with retrieved reference material in the {category} domain."
        )
        correct_information = None
        useful_insights = [
            f"Core takeaway holds up against available {category} reference sources.",
            "Always check the publication date of any cited study or announcement before sharing.",
            f"This topic connects directly with current high-engagement {category} conversations on FAXX.",
        ]
    elif overall == "Unverified":
        summary = (
            f"Insufficient verifiable evidence was found to conclusively confirm or refute '{context['title']}'. "
            "FAXX marks speculative predictions, opinions, or undocumented claims as Unverified."
        )
        correct_information = None
        useful_insights = [
            "Predictions and emerging claims should not be forced into True/False without primary evidence.",
            "Monitor official announcements or peer-reviewed updates as new evidence becomes available.",
        ]
    else:
        summary = (
            f"This {context['platform']} video contains exaggerated or incomplete {category} framing and should not be taken at face value without context."
        )
        snippet_fact = all_sources[0].snippet if all_sources and all_sources[0].snippet else ""
        correct_information = (
            snippet_fact
            or f"Verified {category} guidance emphasizes nuance and primary institutional evidence over viral absolute claims."
        )
        useful_insights = [
            f"Why it spreads: short-form {context['platform']} clips compress complex {category} topics into bold hooks.",
            "Compare specific statistics or medical/financial promises against official portals before acting.",
        ]

    correlations = [
        TrendingCorrelation(
            topic=f"{category} Viral Fact-Checks",
            category=category,
            why_connected=f"High volume of short-form videos making rapid {category.lower()} claims.",
            why_trending=f"Spikes in user-submitted {category.lower()} clips seeking rapid verification.",
            trend_score=84,
        ).model_dump(),
        TrendingCorrelation(
            topic="Short-Form Myth Busting",
            category="General & Viral",
            why_connected="Viewers increasingly verify Reels/Shorts before reposting.",
            why_trending="Growing demand for transparent, timestamped claim verification.",
            trend_score=78,
        ).model_dump(),
    ]

    confidence = 82 if (all_sources and overall != "Unverified") else (62 if overall == "Unverified" else 68)
    overall_sev = _detect_severity(combined, category, overall)

    return {
        "overall_verdict": overall,
        "confidence_score": confidence,
        "evidence_strength": _compute_evidence_strength(confidence, all_sources),
        "context_score": avg_ctx,
        "claim_severity": overall_sev,
        "summary": summary,
        "correct_information": correct_information,
        "conflicting_sources_note": conflicting_note,
        "entities": all_entities,
        "useful_insights": useful_insights,
        "trending_correlations": correlations,
        "claims": claim_results,
        "sources": [s.model_dump() for s in all_sources],
    }


def analyze_video_fact_check(context: dict) -> dict:
    """Run full SRS verification pipeline and return a VideoCheckResponse-ready dict."""
    category = detect_category(f"{context['title']} {context['combined_text']}")
    ai_mode = get_active_ai_provider()

    result = _run_llm_pipeline(context, category) if ai_mode != "grounded-fallback" else None
    if result is None:
        ai_mode = "grounded-fallback"
        result = _run_grounded_fallback(context, category)

    overall_verdict: VerdictType = result["overall_verdict"]
    now = datetime.now(timezone.utc).isoformat()
    excerpt = context["combined_text"][:460] + ("..." if len(context["combined_text"]) > 460 else "")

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
