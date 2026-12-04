"""Versioned contracts for Recommendation Engine inputs and output."""

from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.tickers import normalize_egx_ticker
from app.investor.schemas import InvestorProfilePayload
from app.technical_analysis.schemas import TechnicalSnapshotRead


class RecommendationDecision(StrEnum):
    BUY = "BUY"
    WATCH = "WATCH"
    AVOID = "AVOID"
    EXCLUDED = "EXCLUDED"
    NO_RECOMMENDATION = "NO_RECOMMENDATION"


class ConfidenceLevel(StrEnum):
    HIGH = "High"
    MEDIUM = "Medium"
    LOW = "Low"


class RecommendationEvaluateRequest(BaseModel):
    """Request to evaluate one ticker for the authenticated user."""

    ticker: str = Field(min_length=1, max_length=32)

    @field_validator("ticker")
    @classmethod
    def normalize_ticker(cls, value: str) -> str:
        """EGX symbol: ``comi`` becomes ``COMI.CA``; malformed input is a 422."""
        return normalize_egx_ticker(value)


class RecommendationInputs(BaseModel):
    """Read-only profile and newest valid snapshot used by a decision."""

    model_config = ConfigDict(arbitrary_types_allowed=False)

    user_id: UUID
    ticker: str = Field(min_length=1, max_length=32)
    profile: InvestorProfilePayload | None
    snapshot: TechnicalSnapshotRead | None
    snapshot_status: str | None = None
    allow_non_valid_snapshot: bool = False
    sector: str | None = None
    liquidity_rank_pct: float | None = Field(default=None, ge=0, le=100)

    @field_validator("ticker")
    @classmethod
    def normalize_ticker(cls, value: str) -> str:
        ticker = value.strip().upper()
        if not ticker:
            raise ValueError("ticker must not be empty")
        return ticker

    @model_validator(mode="after")
    def validate_sources(self) -> RecommendationInputs:
        if self.profile is not None:
            if self.profile.user_id != self.user_id:
                raise ValueError("profile belongs to a different user")
            if not self.profile.is_active:
                raise ValueError("only an active confirmed profile may be used")
        if self.snapshot is not None:
            if self.snapshot.ticker.strip().upper() != self.ticker:
                raise ValueError("snapshot ticker does not match requested ticker")
            if (
                self.snapshot.data_quality_status != "valid"
                and not self.allow_non_valid_snapshot
            ):
                raise ValueError("recommendation input snapshot must be valid")
            if (
                self.snapshot_status not in (None, "valid")
                and not self.allow_non_valid_snapshot
            ):
                raise ValueError(
                    "a valid recommendation snapshot must have valid status"
                )
        return self


class FamilyResult(BaseModel):
    score: float | None = Field(default=None, ge=0, le=100)
    state: str | None = None
    min_required: float | None = Field(default=None, ge=0, le=100)
    passed: bool | None = None
    reliable: bool | None = None


class VolatilityResult(BaseModel):
    atr_pct: float | None = Field(default=None, ge=0)
    percentile: float | None = Field(default=None, ge=0, le=100)
    label: str | None = None
    cap: float | None = Field(default=None, ge=0, le=100)
    passed: bool | None = None


class RecommendationFamilies(BaseModel):
    trend: FamilyResult = Field(default_factory=FamilyResult)
    momentum: FamilyResult = Field(default_factory=FamilyResult)
    volume: FamilyResult = Field(default_factory=FamilyResult)
    support_resistance: FamilyResult = Field(default_factory=FamilyResult)
    volatility: VolatilityResult = Field(default_factory=VolatilityResult)


class UserFit(BaseModel):
    risk_profile: str
    horizon: str
    goal: str


class RecommendationDataQuality(BaseModel):
    price_status: str
    last_price_date: date | None


class RecommendationResult(BaseModel):
    """Structured recommendation payload for downstream explanation and APIs."""

    ticker: str
    trading_date: date | None
    snapshot_id: UUID | None = None
    config_version: str
    decision: RecommendationDecision
    reasons: list[str] = Field(default_factory=list)
    watch_reasons: list[str] = Field(default_factory=list)
    confidence: ConfidenceLevel
    setup_score: float | None = Field(default=None, ge=0, le=100)
    regime: str | None = None
    families: RecommendationFamilies = Field(default_factory=RecommendationFamilies)
    indicators: dict[str, float | None] = Field(default_factory=dict)
    user_fit: UserFit | None = None
    rules: dict[str, list[str]] = Field(default_factory=dict)
    what_would_change_it: list[str] = Field(default_factory=list)
    data_quality: RecommendationDataQuality


class RecommendationEvaluationResponse(BaseModel):
    """Result plus the identifier of its persisted audit record."""

    recommendation_id: UUID
    created_at: datetime
    result: RecommendationResult


class RecommendationAuditRead(BaseModel):
    """User-owned audit fields retained for later retrieval and monitoring."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    ticker: str
    trading_date: date | None
    snapshot_id: UUID | None
    config_version: str
    decision: RecommendationDecision
    blockers: list[str]
    confidence: ConfidenceLevel
    created_at: datetime


class RecommendationHistoryRead(BaseModel):
    count: int
    recommendations: list[RecommendationAuditRead]


class RecommendationBatchRequest(BaseModel):
    """Evaluate several tickers at once; defaults to the EGX30 universe."""

    tickers: list[str] | None = Field(default=None, min_length=1, max_length=50)

    @field_validator("tickers")
    @classmethod
    def normalize_tickers(cls, values: list[str] | None) -> list[str] | None:
        if values is None:
            return None
        cleaned = [normalize_egx_ticker(value) for value in values if value.strip()]
        if not cleaned:
            raise ValueError("tickers must not be empty")
        return list(dict.fromkeys(cleaned))


class RecommendationBatchResponse(BaseModel):
    count: int
    evaluations: list[RecommendationEvaluationResponse]
