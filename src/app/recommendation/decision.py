"""Deterministic Recommendation Engine filters and decision gates."""

from __future__ import annotations

import math
from dataclasses import dataclass

from app.recommendation.config import (
    EXTREME_ATR_PERCENTILE,
    family_minimums,
)
from app.recommendation.schemas import RecommendationDecision, RecommendationInputs


@dataclass(frozen=True)
class FamilyGate:
    score: float | None
    minimum: float
    passed: bool | None
    reliable: bool


@dataclass(frozen=True)
class DecisionEvaluation:
    decision: RecommendationDecision
    reasons: tuple[str, ...]
    filters_passed: tuple[str, ...]
    family_gates: dict[str, FamilyGate]
    liquidity_rank_minimum: float | None
    atr_percentile_cap: float | None


def evaluate_decision(
    inputs: RecommendationInputs,
) -> DecisionEvaluation:
    """Apply suitability filters and technical BUY gates to loaded inputs.

    Evaluate all available gates before choosing an outcome. Missing inputs
    block strict-mode recommendations; with the local override they force at
    least WATCH rather than being assumed to pass.
    """
    profile = inputs.profile
    snapshot = inputs.snapshot
    if profile is None:
        return _no_recommendation("active_profile_missing")
    if snapshot is None:
        missing_snapshot_reason = {
            "stale": "stale_snapshot",
            "insufficient_history": "insufficient_history",
            "flagged": "flagged_snapshot",
        }.get(inputs.snapshot_status, "valid_snapshot_missing")
        return _no_recommendation(missing_snapshot_reason)

    indicators = snapshot.indicators
    family_scores = snapshot.scores.get("family_scores", {})
    filters_passed: list[str] = []
    unavailable_inputs: list[str] = []
    # The loader may mark a snapshot saved as valid as stale at read time.
    quality_status = inputs.snapshot_status or snapshot.data_quality_status
    if quality_status == "valid":
        filters_passed.append("data_quality")
    else:
        unavailable_inputs.append(
            {
                "stale": "stale_snapshot",
                "insufficient_history": "insufficient_history",
                "flagged": "flagged_snapshot",
            }.get(quality_status, "flagged_snapshot")
        )

    exclusion_reasons: list[str] = []
    if _ticker_is_excluded(inputs.ticker, profile.excluded_tickers):
        exclusion_reasons.append("ticker_excluded")

    sector_result = _sector_restriction(inputs.sector, profile)
    if sector_result == "missing":
        unavailable_inputs.append("sector_unavailable")
    elif sector_result == "excluded":
        exclusion_reasons.append("sector_restricted")
    else:
        filters_passed.append("user_restrictions")

    # The profile floor is the "top X%" share of the EGX universe a stock must
    # be in (spec 4.5). Ranks are percentiles where 100 is the most liquid, so
    # "top 85%" means rank >= 15, not rank >= 85.
    rank_minimum = liquidity_rank_minimum(profile.liquidity_floor_pct)
    liquidity_rank = _finite_or_none(inputs.liquidity_rank_pct)
    if liquidity_rank is None:
        unavailable_inputs.append("liquidity_rank_unavailable")
    elif liquidity_rank < rank_minimum:
        exclusion_reasons.append("liquidity_below_profile_minimum")
    else:
        filters_passed.append("liquidity")

    atr_percentile = _finite_or_none(indicators.get("atr_pct_percentile_1y"))
    if atr_percentile is None:
        unavailable_inputs.append("volatility_percentile_unavailable")

    mins = family_minimums(profile.risk_profile, profile.investment_horizon)
    required = {
        "trend": mins.trend,
        "momentum": mins.momentum,
        "volume": mins.volume,
        "support_resistance": mins.support_resistance,
    }
    gates: dict[str, FamilyGate] = {}
    for name, minimum in required.items():
        family = family_scores.get(name) or {}
        score = _finite_or_none(family.get("score"))
        reliable = bool(family.get("reliable", name != "volume"))
        if name == "volume" and not reliable:
            gates[name] = FamilyGate(score, minimum, None, False)
        elif score is None:
            unavailable_inputs.append(f"{name}_score_unavailable")
            gates[name] = FamilyGate(None, minimum, None, False)
        else:
            gates[name] = FamilyGate(score, minimum, score >= minimum, reliable)

    atr_cap = float(profile.max_atr_pctl_cap)
    atr_passed = atr_percentile <= atr_cap if atr_percentile is not None else None
    gates["volatility"] = FamilyGate(
        score=atr_percentile,
        minimum=atr_cap,
        passed=atr_passed,
        reliable=atr_percentile is not None,
    )

    blockers = [name for name, gate in gates.items() if gate.passed is False]
    breakdown = bool(indicators.get("breakdown", False))
    trend_score = gates["trend"].score
    momentum_score = gates["momentum"].score
    volume_score = gates["volume"].score
    volume_reliable = gates["volume"].reliable
    avoid = (
        (trend_score is not None and trend_score < 40)
        or breakdown
        or (
            momentum_score is not None
            and momentum_score < 30
            and volume_reliable
            and volume_score is not None
            and volume_score < 40
        )
    )

    if exclusion_reasons:
        decision = RecommendationDecision.EXCLUDED
        reasons = [*exclusion_reasons, *blockers, *unavailable_inputs]
    elif unavailable_inputs and not inputs.allow_non_valid_snapshot:
        decision = RecommendationDecision.NO_RECOMMENDATION
        reasons = [*blockers, *unavailable_inputs]
    elif avoid:
        decision = RecommendationDecision.AVOID
        reasons = ["bearish_technical_trigger", *blockers, *unavailable_inputs]
    elif atr_percentile is not None and atr_percentile > EXTREME_ATR_PERCENTILE:
        decision = RecommendationDecision.WATCH
        reasons = ["extreme_volatility", *blockers, *unavailable_inputs]
    elif blockers or unavailable_inputs:
        decision = RecommendationDecision.WATCH
        reasons = [*blockers, *unavailable_inputs]
    else:
        decision = RecommendationDecision.BUY
        reasons = []

    return DecisionEvaluation(
        decision=decision,
        reasons=tuple(dict.fromkeys(reasons)),
        filters_passed=tuple(filters_passed),
        family_gates=gates,
        liquidity_rank_minimum=rank_minimum,
        atr_percentile_cap=atr_cap,
    )


def liquidity_rank_minimum(liquidity_floor_pct: float) -> float:
    """Lowest liquidity rank percentile inside the profile's top share."""
    return max(0.0, 100.0 - float(liquidity_floor_pct))


def _ticker_is_excluded(ticker: str, excluded: list[str]) -> bool:
    normalized = ticker.strip().upper()
    base_ticker = normalized.removesuffix(".CA")
    excluded_values = {value.strip().upper() for value in excluded}
    return normalized in excluded_values or base_ticker in excluded_values


def _sector_restriction(sector: str | None, profile) -> str:
    excluded = {value.strip().casefold() for value in profile.excluded_sectors}
    preferred = {value.strip().casefold() for value in profile.preferred_sectors}
    if not excluded and not preferred:
        return "pass"
    if sector is None or not sector.strip():
        return "missing"
    normalized_sector = sector.strip().casefold()
    if normalized_sector in excluded:
        return "excluded"
    if preferred and normalized_sector not in preferred:
        return "excluded"
    return "pass"


def _finite_or_none(value: object) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        converted = float(value)
    except (TypeError, ValueError):
        return None
    return converted if math.isfinite(converted) else None


def _no_recommendation(
    reason: str,
    *,
    filters_passed: list[str] | None = None,
    gates: dict[str, FamilyGate] | None = None,
    rank_minimum: float | None = None,
    atr_cap: float | None = None,
) -> DecisionEvaluation:
    return DecisionEvaluation(
        decision=RecommendationDecision.NO_RECOMMENDATION,
        reasons=(reason,),
        filters_passed=tuple(filters_passed or ()),
        family_gates=gates or {},
        liquidity_rank_minimum=rank_minimum,
        atr_percentile_cap=atr_cap,
    )


def _excluded(
    reason: str,
    filters_passed: list[str],
    *,
    rank_minimum: float | None = None,
    atr_cap: float | None = None,
) -> DecisionEvaluation:
    return DecisionEvaluation(
        decision=RecommendationDecision.EXCLUDED,
        reasons=(reason,),
        filters_passed=tuple(filters_passed),
        family_gates={},
        liquidity_rank_minimum=rank_minimum,
        atr_percentile_cap=atr_cap,
    )
