from __future__ import annotations

from datetime import date
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.explanation import service as explanation_service
from app.explanation.service import PreparedExplanationService
from app.recommendation import repository as recommendation_repository
from app.recommendation.schemas import (
    ConfidenceLevel,
    RecommendationDataQuality,
    RecommendationDecision,
    RecommendationResult,
)

TRADING_DATE = date(2026, 11, 24)


class FakeSession:
    def __init__(self, snapshot):
        self.snapshot = snapshot

    async def get(self, _model, _id):
        return self.snapshot


def _recommendation(snapshot_id, *, rsi=54.2) -> RecommendationResult:
    return RecommendationResult(
        ticker="COMI",
        trading_date=TRADING_DATE,
        snapshot_id=snapshot_id,
        config_version="recommendation-v1",
        decision=RecommendationDecision.WATCH,
        confidence=ConfidenceLevel.MEDIUM,
        setup_score=61.0,
        regime="trending",
        indicators={"rsi14": rsi},
        data_quality=RecommendationDataQuality(price_status="valid", last_price_date=TRADING_DATE),
    )


def _log_row(**overrides):
    return SimpleNamespace(blockers=[], **overrides)


def _snapshot(snapshot_id, *, rsi):
    return SimpleNamespace(
        id=snapshot_id,
        ticker="COMI",
        date=TRADING_DATE,
        data_quality_status="valid",
        setup_score=61.0,
        regime="trending",
        indicators={"rsi14": rsi},
    )


@pytest.mark.asyncio
async def test_old_recommendation_is_found_by_exact_fields(monkeypatch):
    captured = {}

    async def find(_session, **kwargs):
        captured.update(kwargs)
        return [_log_row()]

    monkeypatch.setattr(recommendation_repository, "find_matching_recommendation_logs", find)
    snapshot_id = uuid4()

    verified, refreshed = await PreparedExplanationService._verify_owned_recommendation(
        _recommendation(snapshot_id),
        user_id=uuid4(),
        session=FakeSession(_snapshot(snapshot_id, rsi=54.2)),
    )

    assert refreshed is False
    assert verified.indicators == {"rsi14": 54.2}
    assert captured["trading_date"] == TRADING_DATE
    assert captured["decision"] == "WATCH"


@pytest.mark.asyncio
async def test_recomputed_snapshot_uses_stored_values_instead_of_404(monkeypatch):
    async def find(_session, **_kwargs):
        return [_log_row()]

    monkeypatch.setattr(recommendation_repository, "find_matching_recommendation_logs", find)
    snapshot_id = uuid4()

    verified, refreshed = await PreparedExplanationService._verify_owned_recommendation(
        _recommendation(snapshot_id, rsi=99.0),
        user_id=uuid4(),
        session=FakeSession(_snapshot(snapshot_id, rsi=55.0)),
    )

    assert refreshed is True
    assert verified.indicators == {"rsi14": 55.0}


@pytest.mark.asyncio
async def test_unlogged_recommendation_is_rejected(monkeypatch):
    async def find(_session, **_kwargs):
        return []

    monkeypatch.setattr(recommendation_repository, "find_matching_recommendation_logs", find)

    with pytest.raises(HTTPException) as exc:
        await PreparedExplanationService._verify_owned_recommendation(
            _recommendation(None), user_id=uuid4(), session=FakeSession(None)
        )
    assert exc.value.status_code == 404


def test_service_module_exposes_repository():
    assert explanation_service.recommendation_repository is recommendation_repository
