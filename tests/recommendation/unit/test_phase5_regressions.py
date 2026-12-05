"""Phase 5 regressions for the recommendation engine."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.investor.schemas import RiskProfile
from app.recommendation.decision import evaluate_decision, liquidity_rank_minimum
from app.recommendation.schemas import (
    RecommendationBatchRequest,
    RecommendationDecision,
    RecommendationEvaluateRequest,
)
from tests.recommendation.unit.test_decision import _inputs


@pytest.mark.parametrize(
    ("risk", "lowest_passing_rank"),
    [
        (RiskProfile.CONSERVATIVE, 50.0),
        (RiskProfile.MODERATE, 30.0),
        (RiskProfile.AGGRESSIVE, 15.0),
    ],
)
def test_liquidity_floor_is_a_top_share_of_the_universe(
    risk: RiskProfile, lowest_passing_rank: float
) -> None:
    """Spec 4.5: conservative top 50%, moderate top 70%, aggressive top 85%.

    The engine compared the rank with the share itself, so an aggressive
    profile needed rank >= 85 (the top 15%): the riskiest profile got the
    strictest liquidity floor.
    """
    passing = evaluate_decision(_inputs(risk=risk, liquidity_rank_pct=lowest_passing_rank))
    failing = evaluate_decision(
        _inputs(risk=risk, liquidity_rank_pct=lowest_passing_rank - 0.01)
    )

    assert "liquidity" in passing.filters_passed
    assert passing.liquidity_rank_minimum == lowest_passing_rank
    assert failing.decision == RecommendationDecision.EXCLUDED
    assert failing.reasons[0] == "liquidity_below_profile_minimum"


def test_aggressive_floor_is_looser_than_conservative() -> None:
    assert liquidity_rank_minimum(85) < liquidity_rank_minimum(50)


def test_bare_and_lowercase_tickers_become_the_stored_symbol() -> None:
    assert RecommendationEvaluateRequest(ticker=" comi ").ticker == "COMI.CA"
    assert RecommendationEvaluateRequest(ticker="COMI.CA").ticker == "COMI.CA"
    assert RecommendationBatchRequest(tickers=["comi", "COMI.CA", "fwry"]).tickers == [
        "COMI.CA",
        "FWRY.CA",
    ]


@pytest.mark.parametrize("bad", ["../etc", "COMI; DROP", "A" * 20, "CO MI"])
def test_malformed_tickers_are_rejected(bad: str) -> None:
    with pytest.raises(ValidationError):
        RecommendationEvaluateRequest(ticker=bad)
    with pytest.raises(ValidationError):
        RecommendationBatchRequest(tickers=["COMI", bad])


def test_stale_status_from_loader_blocks_a_snapshot_saved_as_valid() -> None:
    """The override path must not count a read-time stale snapshot as valid."""
    inputs = _inputs()
    inputs = inputs.model_copy(
        update={"snapshot_status": "stale", "allow_non_valid_snapshot": True}
    )

    outcome = evaluate_decision(inputs)

    assert "data_quality" not in outcome.filters_passed
    assert "stale_snapshot" in outcome.reasons
    assert outcome.decision != RecommendationDecision.BUY
