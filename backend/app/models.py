"""Pydantic request and response schemas for FAXX API (SRS-aligned)."""

from __future__ import annotations

from typing import Literal, Optional
from pydantic import BaseModel, Field

VerdictType = Literal["Correct", "Partially Correct", "Incorrect", "Unverified"]
StatementType = Literal["FACTUAL CLAIM", "FACT", "OPINION", "PREDICTION"]
SeverityLevel = Literal["Low", "Medium", "High", "Critical"]
EvidenceStrength = Literal["High", "Medium-High", "Medium", "Low"]


class VideoCheckRequest(BaseModel):
    """Payload submitted by a user to fact-check a social video."""

    url: str = Field(..., min_length=5, description="Video URL from YouTube, Instagram, TikTok, X, etc.")
    manual_transcript: Optional[str] = Field(
        default=None,
        description="Optional fallback transcript or on-screen text if the platform blocks automated fetching.",
    )
    force_refresh: bool = Field(
        default=False,
        description="Bypass cached verdict and re-run verification.",
    )


class SourceItem(BaseModel):
    """Verified external reference supporting a fact-check verdict."""

    title: str
    url: str
    domain: str
    snippet: str = ""
    credibility_tag: str = "Web Source"
    tier: int = Field(default=3, ge=1, le=3, description="Tier 1: Official/Research, Tier 2: Fact-Check/Reputable News, Tier 3: General Web")
    published_date: Optional[str] = None


class ClaimResult(BaseModel):
    """Single factual claim extracted from the video and its verification outcome."""

    claim_text: str
    timestamp_label: str = "0:00"
    statement_type: StatementType = "FACTUAL CLAIM"
    verdict: VerdictType
    confidence: int = 80
    severity: SeverityLevel = "Low"
    context_score: int = 85
    context_gap: Optional[str] = None
    entities: list[str] = Field(default_factory=list)
    explanation: str
    correct_info: Optional[str] = None
    sources: list[SourceItem] = Field(default_factory=list)


class CorrectionItem(BaseModel):
    """Timestamped paragraph-level correction for a specific claim."""

    timestamp_label: str = "0:00"
    verdict: VerdictType = "Incorrect"
    claim_text: str
    correction: str


class TrendingCorrelation(BaseModel):
    """A trending topic correlated with the checked video."""

    topic: str
    category: str
    why_connected: str
    why_trending: Optional[str] = None
    trend_score: int = 80
    search_count: int = 1
    fact_check_count: int = 1


class VideoCheckResponse(BaseModel):
    """Complete fact-check report returned by FAXX."""

    id: str
    normalized_url: str
    original_url: str
    platform: str
    input_method: str = "url"
    title: str
    creator: str = "Unknown Creator"
    thumbnail_url: Optional[str] = None
    duration_sec: Optional[int] = None
    category: str
    overall_verdict: VerdictType
    verdict_badge: str
    confidence_score: int
    evidence_strength: EvidenceStrength = "Medium-High"
    context_score: int = 85
    claim_severity: SeverityLevel = "Low"
    summary: str
    useful_insights: list[str] = Field(default_factory=list)
    correct_information: Optional[str] = None
    corrections: list[CorrectionItem] = Field(default_factory=list)
    conflicting_sources_note: Optional[str] = None
    entities: list[str] = Field(default_factory=list)
    trending_correlations: list[TrendingCorrelation] = Field(default_factory=list)
    claims: list[ClaimResult] = Field(default_factory=list)
    sources: list[SourceItem] = Field(default_factory=list)
    transcript_excerpt: str = ""
    ai_mode: str = "grounded-fallback"
    check_count: int = 1
    dispute_count: int = 0
    flagged_for_review: bool = False
    created_at: str
    last_checked_at: str = ""
    disclaimer: str = ""
    cached: bool = False


class DisputeRequest(BaseModel):
    """User report disputing a fact-check verdict."""

    reason: str = Field(..., min_length=3, max_length=500)


class UserRegisterRequest(BaseModel):
    """Create a FAXX user account for saved verification history."""

    name: str = Field(..., min_length=2, max_length=80)
    email: str = Field(..., min_length=5, max_length=120)
    password: str = Field(..., min_length=6, max_length=120)


class UserLoginRequest(BaseModel):
    """Authenticate an existing FAXX user."""

    email: str = Field(..., min_length=5, max_length=120)
    password: str = Field(..., min_length=1, max_length=120)


class TrustedSourceCreate(BaseModel):
    """Admin payload to add or update a trusted or blocked source domain."""

    domain: str = Field(..., min_length=3, max_length=120)
    name: str = Field(..., min_length=2, max_length=120)
    tier: int = Field(default=2, ge=1, le=3)
    source_type: str = Field(default="Trusted News / Fact-Check", max_length=60)
    status: Literal["trusted", "blocked"] = "trusted"


class TrendingTopicUpdate(BaseModel):
    """Admin payload to manage trending topic visibility or boost."""

    pinned: Optional[bool] = None
    hidden: Optional[bool] = None
    trend_score: Optional[int] = Field(default=None, ge=0, le=200)
    why_trending: Optional[str] = Field(default=None, max_length=260)


class DisputeResolveRequest(BaseModel):
    """Admin action to resolve or dismiss a flagged dispute."""

    status: Literal["resolved", "dismissed"] = "resolved"
    admin_note: str = Field(default="", max_length=300)


class AdminVerdictUpdate(BaseModel):
    """Admin override for a video check verdict or review flag."""

    overall_verdict: Optional[VerdictType] = None
    flagged_for_review: Optional[bool] = None
