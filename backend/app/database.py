"""SQLite persistence layer for FAXX videos, claims, users, sources, trending topics, disputes, and API logs."""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Iterator, Optional

from app.config import DB_PATH, SRS_DISCLAIMER
from app.services.mongo_auth import (
    count_users_mongo,
    get_user_by_token_mongo,
    is_mongo_auth_enabled,
    login_user_mongo,
    register_user_mongo,
)


@contextmanager
def get_conn() -> Iterator[sqlite3.Connection]:
    """Yield a SQLite connection with row dictionary access."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, definition: str) -> None:
    """Add missing columns safely when upgrading an existing SQLite database."""
    cols = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in cols:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def init_db() -> None:
    """Create all SRS database tables and apply incremental migrations if needed."""
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                email TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'user',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS user_sessions (
                token TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users (id)
            );

            CREATE TABLE IF NOT EXISTS video_checks (
                id TEXT PRIMARY KEY,
                user_id TEXT,
                normalized_url TEXT UNIQUE NOT NULL,
                original_url TEXT NOT NULL,
                platform TEXT NOT NULL,
                input_method TEXT NOT NULL DEFAULT 'url',
                title TEXT NOT NULL,
                creator TEXT NOT NULL,
                thumbnail_url TEXT,
                duration_sec INTEGER,
                category TEXT NOT NULL,
                overall_verdict TEXT NOT NULL,
                verdict_badge TEXT NOT NULL,
                confidence_score INTEGER NOT NULL,
                evidence_strength TEXT NOT NULL DEFAULT 'Medium-High',
                context_score INTEGER NOT NULL DEFAULT 85,
                claim_severity TEXT NOT NULL DEFAULT 'Low',
                summary TEXT NOT NULL,
                useful_insights_json TEXT NOT NULL,
                correct_information TEXT,
                conflicting_sources_note TEXT,
                entities_json TEXT NOT NULL DEFAULT '[]',
                trending_correlations_json TEXT NOT NULL,
                claims_json TEXT NOT NULL,
                sources_json TEXT NOT NULL,
                transcript_excerpt TEXT NOT NULL,
                ai_mode TEXT NOT NULL,
                check_count INTEGER NOT NULL DEFAULT 1,
                dispute_count INTEGER NOT NULL DEFAULT 0,
                flagged_for_review INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS claims (
                id TEXT PRIMARY KEY,
                check_id TEXT NOT NULL,
                claim_text TEXT NOT NULL,
                timestamp_label TEXT NOT NULL,
                statement_type TEXT NOT NULL DEFAULT 'FACTUAL CLAIM',
                category TEXT NOT NULL,
                verdict TEXT NOT NULL,
                confidence INTEGER NOT NULL DEFAULT 80,
                severity TEXT NOT NULL DEFAULT 'Low',
                context_score INTEGER NOT NULL DEFAULT 85,
                explanation TEXT NOT NULL,
                correct_info TEXT,
                entities_json TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL,
                FOREIGN KEY (check_id) REFERENCES video_checks (id)
            );

            CREATE TABLE IF NOT EXISTS trusted_sources (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                domain TEXT UNIQUE NOT NULL,
                name TEXT NOT NULL,
                tier INTEGER NOT NULL DEFAULT 2,
                source_type TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'trusted',
                added_by TEXT NOT NULL DEFAULT 'system',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS trending_topics (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                topic_name TEXT UNIQUE NOT NULL,
                category TEXT NOT NULL,
                why_trending TEXT NOT NULL DEFAULT '',
                search_count INTEGER NOT NULL DEFAULT 1,
                fact_check_count INTEGER NOT NULL DEFAULT 1,
                trend_score INTEGER NOT NULL DEFAULT 80,
                pinned INTEGER NOT NULL DEFAULT 0,
                hidden INTEGER NOT NULL DEFAULT 0,
                sample_check_id TEXT,
                sample_verdict TEXT,
                last_updated TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS disputes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                check_id TEXT NOT NULL,
                reason TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'open',
                admin_note TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                FOREIGN KEY (check_id) REFERENCES video_checks (id)
            );

            CREATE TABLE IF NOT EXISTS api_usage_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                endpoint TEXT NOT NULL,
                provider TEXT NOT NULL,
                status_code INTEGER NOT NULL,
                latency_ms INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );
            """
        )

        # Safe migrations for pre-existing faxx.db files
        _ensure_column(conn, "video_checks", "user_id", "TEXT")
        _ensure_column(conn, "video_checks", "input_method", "TEXT NOT NULL DEFAULT 'url'")
        _ensure_column(conn, "video_checks", "evidence_strength", "TEXT NOT NULL DEFAULT 'Medium-High'")
        _ensure_column(conn, "video_checks", "context_score", "INTEGER NOT NULL DEFAULT 85")
        _ensure_column(conn, "video_checks", "claim_severity", "TEXT NOT NULL DEFAULT 'Low'")
        _ensure_column(conn, "video_checks", "conflicting_sources_note", "TEXT")
        _ensure_column(conn, "video_checks", "entities_json", "TEXT NOT NULL DEFAULT '[]'")
        _ensure_column(conn, "video_checks", "flagged_for_review", "INTEGER NOT NULL DEFAULT 0")
        _ensure_column(conn, "disputes", "status", "TEXT NOT NULL DEFAULT 'open'")
        _ensure_column(conn, "disputes", "admin_note", "TEXT NOT NULL DEFAULT ''")


def _safe_json_loads(raw: Optional[str], fallback: object) -> object:
    if not raw:
        return fallback
    try:
        return json.loads(raw)
    except Exception:
        return fallback


def _row_to_dict(row: sqlite3.Row, cached: bool = False) -> dict:
    """Convert a database row into a VideoCheckResponse-compatible dict."""
    keys = row.keys()
    claims_list = _safe_json_loads(row["claims_json"], [])
    from app.services.fact_checker import build_timestamped_corrections

    return {
        "id": row["id"],
        "normalized_url": row["normalized_url"],
        "original_url": row["original_url"],
        "platform": row["platform"],
        "input_method": row["input_method"] if "input_method" in keys else "url",
        "title": row["title"],
        "creator": row["creator"],
        "thumbnail_url": row["thumbnail_url"],
        "duration_sec": row["duration_sec"],
        "category": row["category"],
        "overall_verdict": row["overall_verdict"],
        "verdict_badge": row["verdict_badge"],
        "confidence_score": row["confidence_score"],
        "evidence_strength": row["evidence_strength"] if "evidence_strength" in keys else "Medium-High",
        "context_score": row["context_score"] if "context_score" in keys else 85,
        "claim_severity": row["claim_severity"] if "claim_severity" in keys else "Low",
        "summary": row["summary"],
        "useful_insights": _safe_json_loads(row["useful_insights_json"], []),
        "correct_information": row["correct_information"],
        "corrections": build_timestamped_corrections(claims_list, row["correct_information"]),
        "conflicting_sources_note": row["conflicting_sources_note"] if "conflicting_sources_note" in keys else None,
        "entities": _safe_json_loads(row["entities_json"], []) if "entities_json" in keys else [],
        "trending_correlations": _safe_json_loads(row["trending_correlations_json"], []),
        "claims": claims_list,
        "sources": _safe_json_loads(row["sources_json"], []),
        "transcript_excerpt": row["transcript_excerpt"],
        "ai_mode": row["ai_mode"],
        "check_count": row["check_count"],
        "dispute_count": row["dispute_count"],
        "flagged_for_review": bool(row["flagged_for_review"]) if "flagged_for_review" in keys else False,
        "created_at": row["created_at"],
        "last_checked_at": row["updated_at"],
        "disclaimer": SRS_DISCLAIMER,
        "cached": cached,
    }


def _hash_password(password: str, salt: Optional[str] = None) -> str:
    salt_val = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt_val.encode("utf-8"), 120_000).hex()
    return f"{salt_val}${digest}"


def _verify_password(password: str, stored_hash: str) -> bool:
    if "$" not in stored_hash:
        return False
    salt_val, _ = stored_hash.split("$", 1)
    return hmac.compare_digest(_hash_password(password, salt_val), stored_hash)


def register_user(name: str, email: str, password: str) -> dict:
    """Create a user account and return public user info + session token."""
    if is_mongo_auth_enabled():
        return register_user_mongo(name, email, password, _hash_password)
    clean_email = email.strip().lower()
    now = datetime.now(timezone.utc).isoformat()
    user_id = uuid.uuid4().hex[:12]
    token = secrets.token_urlsafe(32)
    with get_conn() as conn:
        existing = conn.execute("SELECT id FROM users WHERE email = ?", (clean_email,)).fetchone()
        if existing:
            raise ValueError("An account with this email already exists.")
        conn.execute(
            "INSERT INTO users (id, name, email, password_hash, role, created_at) VALUES (?, ?, ?, ?, 'user', ?)",
            (user_id, name.strip(), clean_email, _hash_password(password), now),
        )
        conn.execute(
            "INSERT INTO user_sessions (token, user_id, created_at) VALUES (?, ?, ?)",
            (token, user_id, now),
        )
    return {"id": user_id, "name": name.strip(), "email": clean_email, "role": "user", "token": token}


def login_user(email: str, password: str) -> Optional[dict]:
    """Verify credentials and issue a new session token."""
    if is_mongo_auth_enabled():
        return login_user_mongo(email, password, _verify_password)
    clean_email = email.strip().lower()
    now = datetime.now(timezone.utc).isoformat()
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM users WHERE email = ?", (clean_email,)).fetchone()
        if not row or not _verify_password(password, row["password_hash"]):
            return None
        token = secrets.token_urlsafe(32)
        conn.execute(
            "INSERT INTO user_sessions (token, user_id, created_at) VALUES (?, ?, ?)",
            (token, row["id"], now),
        )
        return {
            "id": row["id"],
            "name": row["name"],
            "email": row["email"],
            "role": row["role"],
            "token": token,
        }


def get_user_by_token(token: Optional[str]) -> Optional[dict]:
    """Return user record for a Bearer/session token."""
    if not token:
        return None
    if is_mongo_auth_enabled():
        return get_user_by_token_mongo(token)
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT u.id, u.name, u.email, u.role, u.created_at
            FROM user_sessions s
            JOIN users u ON u.id = s.user_id
            WHERE s.token = ?
            """,
            (token,),
        ).fetchone()
        return dict(row) if row else None


def get_check_by_normalized_url(normalized_url: str) -> Optional[dict]:
    """Return an existing check if this normalized URL has already been verified."""
    with get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM video_checks WHERE normalized_url = ?",
            (normalized_url,),
        ).fetchone()
        if not row:
            return None
        now = datetime.now(timezone.utc).isoformat()
        conn.execute(
            "UPDATE video_checks SET check_count = check_count + 1, updated_at = ? WHERE id = ?",
            (now, row["id"]),
        )
        _bump_correlated_topics(conn, _safe_json_loads(row["trending_correlations_json"], []), row["category"], row["id"], row["overall_verdict"], now)
        updated = conn.execute("SELECT * FROM video_checks WHERE id = ?", (row["id"],)).fetchone()
        return _row_to_dict(updated, cached=True)


def get_check_by_id(check_id: str) -> Optional[dict]:
    """Fetch a single fact-check report by its short ID."""
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM video_checks WHERE id = ?", (check_id,)).fetchone()
        return _row_to_dict(row) if row else None


def _bump_correlated_topics(
    conn: sqlite3.Connection,
    correlations: list[dict],
    default_category: str,
    check_id: str,
    verdict: str,
    now: str,
) -> None:
    """Update or insert trending topic metrics from a check's correlations."""
    for corr in correlations:
        topic_name = str(corr.get("topic", "")).strip()
        if not topic_name:
            continue
        category = str(corr.get("category") or default_category)
        why_trending = str(corr.get("why_trending") or corr.get("why_connected") or "High recent verification activity.")
        base_score = int(corr.get("trend_score", 80))
        existing = conn.execute("SELECT * FROM trending_topics WHERE topic_name = ?", (topic_name,)).fetchone()
        if not existing:
            conn.execute(
                """
                INSERT INTO trending_topics (
                    topic_name, category, why_trending, search_count, fact_check_count,
                    trend_score, pinned, hidden, sample_check_id, sample_verdict, last_updated
                ) VALUES (?, ?, ?, 1, 1, ?, 0, 0, ?, ?, ?)
                """,
                (topic_name, category, why_trending, base_score, check_id, verdict, now),
            )
        else:
            new_score = max(int(existing["trend_score"]), base_score) + 1
            conn.execute(
                """
                UPDATE trending_topics
                SET search_count = search_count + 1,
                    fact_check_count = fact_check_count + 1,
                    trend_score = ?,
                    why_trending = CASE WHEN ? != '' THEN ? ELSE why_trending END,
                    sample_check_id = COALESCE(sample_check_id, ?),
                    sample_verdict = COALESCE(sample_verdict, ?),
                    last_updated = ?
                WHERE id = ?
                """,
                (min(200, new_score), why_trending, why_trending, check_id, verdict, now, existing["id"]),
            )


def save_check(report: dict, user_id: Optional[str] = None) -> dict:
    """Insert or update a fact-check report, normalized claims, and trending topic metrics."""
    now = datetime.now(timezone.utc).isoformat()
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO video_checks (
                id, user_id, normalized_url, original_url, platform, input_method, title, creator,
                thumbnail_url, duration_sec, category, overall_verdict, verdict_badge, confidence_score,
                evidence_strength, context_score, claim_severity, summary, useful_insights_json,
                correct_information, conflicting_sources_note, entities_json,
                trending_correlations_json, claims_json, sources_json, transcript_excerpt,
                ai_mode, check_count, dispute_count, flagged_for_review, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(normalized_url) DO UPDATE SET
                user_id = COALESCE(excluded.user_id, video_checks.user_id),
                input_method = excluded.input_method,
                title = excluded.title,
                creator = excluded.creator,
                thumbnail_url = excluded.thumbnail_url,
                duration_sec = excluded.duration_sec,
                category = excluded.category,
                overall_verdict = excluded.overall_verdict,
                verdict_badge = excluded.verdict_badge,
                confidence_score = excluded.confidence_score,
                evidence_strength = excluded.evidence_strength,
                context_score = excluded.context_score,
                claim_severity = excluded.claim_severity,
                summary = excluded.summary,
                useful_insights_json = excluded.useful_insights_json,
                correct_information = excluded.correct_information,
                conflicting_sources_note = excluded.conflicting_sources_note,
                entities_json = excluded.entities_json,
                trending_correlations_json = excluded.trending_correlations_json,
                claims_json = excluded.claims_json,
                sources_json = excluded.sources_json,
                transcript_excerpt = excluded.transcript_excerpt,
                ai_mode = excluded.ai_mode,
                check_count = video_checks.check_count + 1,
                updated_at = excluded.updated_at
            """,
            (
                report["id"],
                user_id,
                report["normalized_url"],
                report["original_url"],
                report["platform"],
                report.get("input_method", "url"),
                report["title"],
                report["creator"],
                report.get("thumbnail_url"),
                report.get("duration_sec"),
                report["category"],
                report["overall_verdict"],
                report["verdict_badge"],
                report["confidence_score"],
                report.get("evidence_strength", "Medium-High"),
                report.get("context_score", 85),
                report.get("claim_severity", "Low"),
                report["summary"],
                json.dumps(report["useful_insights"]),
                report.get("correct_information"),
                report.get("conflicting_sources_note"),
                json.dumps(report.get("entities", [])),
                json.dumps(report["trending_correlations"]),
                json.dumps(report["claims"]),
                json.dumps(report["sources"]),
                report["transcript_excerpt"],
                report["ai_mode"],
                report.get("check_count", 1),
                report.get("dispute_count", 0),
                1 if report.get("flagged_for_review") else 0,
                report.get("created_at", now),
                now,
            ),
        )
        row = conn.execute(
            "SELECT * FROM video_checks WHERE normalized_url = ?",
            (report["normalized_url"],),
        ).fetchone()
        check_id = row["id"]

        # Sync normalized claims table for querying & admin review
        conn.execute("DELETE FROM claims WHERE check_id = ?", (check_id,))
        for idx, claim in enumerate(report.get("claims", [])):
            conn.execute(
                """
                INSERT INTO claims (
                    id, check_id, claim_text, timestamp_label, statement_type, category,
                    verdict, confidence, severity, context_score, explanation, correct_info,
                    entities_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    f"{check_id}_c{idx + 1}",
                    check_id,
                    claim.get("claim_text", ""),
                    claim.get("timestamp_label", "0:00"),
                    claim.get("statement_type", "FACTUAL CLAIM"),
                    report["category"],
                    claim.get("verdict", report["overall_verdict"]),
                    int(claim.get("confidence", report["confidence_score"])),
                    claim.get("severity", report.get("claim_severity", "Low")),
                    int(claim.get("context_score", report.get("context_score", 85))),
                    claim.get("explanation", ""),
                    claim.get("correct_info"),
                    json.dumps(claim.get("entities", [])),
                    now,
                ),
            )

        _bump_correlated_topics(
            conn,
            report.get("trending_correlations", []),
            report["category"],
            check_id,
            report["overall_verdict"],
            now,
        )
        return _row_to_dict(row, cached=False)


def list_trending_checks(
    category: Optional[str] = None,
    verdict: Optional[str] = None,
    search: Optional[str] = None,
    user_id: Optional[str] = None,
    limit: int = 24,
) -> list[dict]:
    """Return trending fact-checked videos sorted by check popularity and recency."""
    query = "SELECT * FROM video_checks WHERE 1=1"
    params: list = []

    if category and category.lower() != "all":
        query += " AND LOWER(category) = LOWER(?)"
        params.append(category)

    if verdict and verdict.lower() != "all":
        query += " AND LOWER(overall_verdict) = LOWER(?)"
        params.append(verdict)

    if user_id:
        query += " AND user_id = ?"
        params.append(user_id)

    if search:
        query += " AND (LOWER(title) LIKE ? OR LOWER(summary) LIKE ? OR LOWER(category) LIKE ? OR LOWER(entities_json) LIKE ?)"
        pattern = f"%{search.strip().lower()}%"
        params.extend([pattern, pattern, pattern, pattern])

    query += " ORDER BY check_count DESC, updated_at DESC LIMIT ?"
    params.append(limit)

    with get_conn() as conn:
        rows = conn.execute(query, params).fetchall()
        return [_row_to_dict(row) for row in rows]


def get_trending_topics_summary(include_hidden: bool = False) -> list[dict]:
    """Return trending topics ranked by pinned status, trend_score, and verification volume."""
    with get_conn() as conn:
        where = "" if include_hidden else "WHERE hidden = 0"
        rows = conn.execute(
            f"""
            SELECT id, topic_name, category, why_trending, search_count, fact_check_count,
                   trend_score, pinned, hidden, sample_check_id, sample_verdict, last_updated
            FROM trending_topics
            {where}
            ORDER BY pinned DESC, trend_score DESC, fact_check_count DESC
            LIMIT 20
            """
        ).fetchall()

    return [
        {
            "id": row["id"],
            "topic": row["topic_name"],
            "category": row["category"],
            "why_trending": row["why_trending"],
            "search_count": row["search_count"],
            "checks_count": row["fact_check_count"],
            "trend_score": row["trend_score"],
            "pinned": bool(row["pinned"]),
            "hidden": bool(row["hidden"]),
            "sample_check_id": row["sample_check_id"],
            "sample_verdict": row["sample_verdict"],
            "last_updated": row["last_updated"],
        }
        for row in rows
    ]


def record_dispute(check_id: str, reason: str) -> Optional[int]:
    """Store a user dispute for a check and flag the check for admin review."""
    now = datetime.now(timezone.utc).isoformat()
    with get_conn() as conn:
        exists = conn.execute("SELECT id FROM video_checks WHERE id = ?", (check_id,)).fetchone()
        if not exists:
            return None
        conn.execute(
            "INSERT INTO disputes (check_id, reason, status, created_at) VALUES (?, ?, 'open', ?)",
            (check_id, reason, now),
        )
        conn.execute(
            "UPDATE video_checks SET dispute_count = dispute_count + 1, flagged_for_review = 1 WHERE id = ?",
            (check_id,),
        )
        row = conn.execute("SELECT dispute_count FROM video_checks WHERE id = ?", (check_id,)).fetchone()
        return int(row["dispute_count"])


def list_trusted_sources() -> list[dict]:
    """Return all configured trusted and blocked domains ordered by tier."""
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT id, domain, name, tier, source_type, status, added_by, created_at "
            "FROM trusted_sources ORDER BY status ASC, tier ASC, domain ASC"
        ).fetchall()
        return [dict(r) for r in rows]


def upsert_trusted_source(domain: str, name: str, tier: int, source_type: str, status: str, added_by: str = "admin") -> dict:
    """Create or update a domain entry in trusted_sources."""
    clean_domain = domain.strip().lower().replace("https://", "").replace("http://", "").replace("www.", "").split("/")[0]
    now = datetime.now(timezone.utc).isoformat()
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO trusted_sources (domain, name, tier, source_type, status, added_by, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(domain) DO UPDATE SET
                name = excluded.name,
                tier = excluded.tier,
                source_type = excluded.source_type,
                status = excluded.status,
                added_by = excluded.added_by
            """,
            (clean_domain, name.strip(), tier, source_type.strip(), status, added_by, now),
        )
        row = conn.execute("SELECT * FROM trusted_sources WHERE domain = ?", (clean_domain,)).fetchone()
        return dict(row)


def delete_trusted_source(source_id: int) -> bool:
    """Delete a trusted/blocked source entry by ID."""
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM trusted_sources WHERE id = ?", (source_id,))
        return cur.rowcount > 0


def get_domain_policy(domain: str) -> Optional[dict]:
    """Look up whether a domain (or parent domain) is explicitly trusted or blocked."""
    clean = domain.lower().replace("www.", "")
    with get_conn() as conn:
        rows = conn.execute("SELECT domain, name, tier, source_type, status FROM trusted_sources").fetchall()
    for r in rows:
        target = r["domain"].lower()
        if clean == target or clean.endswith("." + target):
            return dict(r)
    return None


def log_api_usage(endpoint: str, provider: str, status_code: int, latency_ms: int = 0) -> None:
    """Record API call metrics for admin monitoring."""
    now = datetime.now(timezone.utc).isoformat()
    try:
        with get_conn() as conn:
            conn.execute(
                "INSERT INTO api_usage_logs (endpoint, provider, status_code, latency_ms, created_at) VALUES (?, ?, ?, ?, ?)",
                (endpoint, provider, status_code, latency_ms, now),
            )
    except Exception:
        pass


def get_last_api_status(provider_prefix: str) -> Optional[int]:
    """Return the most recent logged HTTP status code for a provider prefix (e.g. 'openai:')."""
    try:
        with get_conn() as conn:
            row = conn.execute(
                "SELECT status_code FROM api_usage_logs WHERE provider LIKE ? ORDER BY id DESC LIMIT 1",
                (f"{provider_prefix}%",),
            ).fetchone()
            return int(row["status_code"]) if row else None
    except Exception:
        return None


def get_admin_dashboard_data() -> dict:
    """Aggregate system statistics, flagged checks, disputes, sources, topics, and API usage."""
    with get_conn() as conn:
        total_videos = int(conn.execute("SELECT COUNT(*) AS c FROM video_checks").fetchone()["c"])
        total_claims = int(conn.execute("SELECT COUNT(*) AS c FROM claims").fetchone()["c"])
        if is_mongo_auth_enabled():
            try:
                total_users = count_users_mongo()
            except Exception:
                total_users = int(conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"])
        else:
            total_users = int(conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"])
        open_disputes = int(conn.execute("SELECT COUNT(*) AS c FROM disputes WHERE status = 'open'").fetchone()["c"])
        flagged_videos = int(conn.execute("SELECT COUNT(*) AS c FROM video_checks WHERE flagged_for_review = 1").fetchone()["c"])

        verdict_rows = conn.execute(
            "SELECT overall_verdict, COUNT(*) AS c FROM video_checks GROUP BY overall_verdict"
        ).fetchall()
        verdict_breakdown = {r["overall_verdict"]: int(r["c"]) for r in verdict_rows}

        recent_checks = [
            _row_to_dict(r)
            for r in conn.execute("SELECT * FROM video_checks ORDER BY updated_at DESC LIMIT 30").fetchall()
        ]

        disputes = [
            dict(r)
            for r in conn.execute(
                """
                SELECT d.id, d.check_id, d.reason, d.status, d.admin_note, d.created_at,
                       v.title AS video_title, v.overall_verdict
                FROM disputes d
                LEFT JOIN video_checks v ON v.id = d.check_id
                ORDER BY CASE WHEN d.status = 'open' THEN 0 ELSE 1 END, d.created_at DESC
                LIMIT 40
                """
            ).fetchall()
        ]

        api_stats = [
            dict(r)
            for r in conn.execute(
                """
                SELECT endpoint, provider, COUNT(*) AS calls,
                       ROUND(AVG(latency_ms)) AS avg_latency_ms,
                       SUM(CASE WHEN status_code >= 400 THEN 1 ELSE 0 END) AS errors
                FROM api_usage_logs
                GROUP BY endpoint, provider
                ORDER BY calls DESC
                LIMIT 30
                """
            ).fetchall()
        ]
        summary_row = conn.execute(
            """
            SELECT
                COUNT(*) AS total_calls,
                SUM(CASE WHEN status_code >= 400 THEN 1 ELSE 0 END) AS total_errors,
                SUM(CASE WHEN provider = 'cache' THEN 1 ELSE 0 END) AS cache_hits,
                SUM(CASE WHEN endpoint LIKE 'llm:%' THEN 1 ELSE 0 END) AS ai_model_calls
            FROM api_usage_logs
            """
        ).fetchone()
        total_api_calls = int(summary_row["total_calls"] or 0)
        api_summary = {
            "total_calls": total_api_calls,
            "ai_model_calls": int(summary_row["ai_model_calls"] or 0),
            "cache_hits": int(summary_row["cache_hits"] or 0),
            "total_errors": int(summary_row["total_errors"] or 0),
        }

    return {
        "stats": {
            "total_videos": total_videos,
            "total_claims": total_claims,
            "total_users": total_users,
            "open_disputes": open_disputes,
            "flagged_videos": flagged_videos,
            "total_api_calls": total_api_calls,
            "verdict_breakdown": verdict_breakdown,
        },
        "checks": recent_checks,
        "disputes": disputes,
        "trusted_sources": list_trusted_sources(),
        "trending_topics": get_trending_topics_summary(include_hidden=True),
        "api_usage": api_stats,
        "api_summary": api_summary,
    }


def update_admin_check(check_id: str, overall_verdict: Optional[str] = None, flagged_for_review: Optional[bool] = None) -> Optional[dict]:
    """Allow an admin to update a check's verdict or clear/set its review flag."""
    badge_map = {
        "Correct": "NO CAP — Correct",
        "Partially Correct": "HALF-BAKED — Partially Correct",
        "Incorrect": "CAP — Incorrect",
        "Unverified": "UNVERIFIED — Insufficient Evidence",
    }
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM video_checks WHERE id = ?", (check_id,)).fetchone()
        if not row:
            return None
        new_verdict = overall_verdict or row["overall_verdict"]
        new_badge = badge_map.get(new_verdict, row["verdict_badge"])
        new_flag = row["flagged_for_review"] if flagged_for_review is None else (1 if flagged_for_review else 0)
        conn.execute(
            "UPDATE video_checks SET overall_verdict = ?, verdict_badge = ?, flagged_for_review = ?, updated_at = ? WHERE id = ?",
            (new_verdict, new_badge, new_flag, datetime.now(timezone.utc).isoformat(), check_id),
        )
        updated = conn.execute("SELECT * FROM video_checks WHERE id = ?", (check_id,)).fetchone()
        return _row_to_dict(updated)


def delete_check(check_id: str) -> bool:
    """Remove an inappropriate or spam video check and its child records."""
    with get_conn() as conn:
        conn.execute("DELETE FROM claims WHERE check_id = ?", (check_id,))
        conn.execute("DELETE FROM disputes WHERE check_id = ?", (check_id,))
        cur = conn.execute("DELETE FROM video_checks WHERE id = ?", (check_id,))
        return cur.rowcount > 0


def resolve_dispute(dispute_id: int, status: str, admin_note: str = "") -> Optional[dict]:
    """Mark a dispute as resolved or dismissed."""
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM disputes WHERE id = ?", (dispute_id,)).fetchone()
        if not row:
            return None
        conn.execute(
            "UPDATE disputes SET status = ?, admin_note = ? WHERE id = ?",
            (status, admin_note, dispute_id),
        )
        updated = conn.execute("SELECT * FROM disputes WHERE id = ?", (dispute_id,)).fetchone()
        return dict(updated)


def update_trending_topic(
    topic_id: int,
    pinned: Optional[bool] = None,
    hidden: Optional[bool] = None,
    trend_score: Optional[int] = None,
    why_trending: Optional[str] = None,
) -> Optional[dict]:
    """Update admin moderation controls for a trending topic."""
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM trending_topics WHERE id = ?", (topic_id,)).fetchone()
        if not row:
            return None
        conn.execute(
            """
            UPDATE trending_topics
            SET pinned = ?, hidden = ?, trend_score = ?, why_trending = ?, last_updated = ?
            WHERE id = ?
            """,
            (
                row["pinned"] if pinned is None else (1 if pinned else 0),
                row["hidden"] if hidden is None else (1 if hidden else 0),
                row["trend_score"] if trend_score is None else trend_score,
                row["why_trending"] if why_trending is None else why_trending,
                datetime.now(timezone.utc).isoformat(),
                topic_id,
            ),
        )
        updated = conn.execute("SELECT * FROM trending_topics WHERE id = ?", (topic_id,)).fetchone()
        return dict(updated)


def count_checks() -> int:
    """Return total stored video checks."""
    with get_conn() as conn:
        row = conn.execute("SELECT COUNT(*) AS cnt FROM video_checks").fetchone()
        return int(row["cnt"])


def count_trusted_sources() -> int:
    """Return count of trusted sources configured."""
    with get_conn() as conn:
        row = conn.execute("SELECT COUNT(*) AS cnt FROM trusted_sources").fetchone()
        return int(row["cnt"])
