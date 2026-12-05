"""Phase 7 regressions: bugs found while using rules, alerts and runs live."""

from __future__ import annotations

import asyncio
import sys
from datetime import UTC, date, datetime
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import httpx
import pytest
import pytest_asyncio
from pydantic import ValidationError
from sqlalchemy import delete, select, text

from app.db.session import SessionLocal, engine
from app.main import app
from app.monitoring.models.alert import Alert
from app.monitoring.models.monitoring_rule import MonitoringRule
from app.monitoring.models.monitoring_rule_state import MonitoringRuleState
from app.monitoring.models.monitoring_run import MonitoringRun
from app.monitoring.repositories import rule_repository, state_repository
from app.monitoring.schemas.market_data import (
    EvaluationResult,
    MarketDataPoint,
    TechnicalSignals,
)
from app.monitoring.schemas.rules import RuleCreateRequest, RuleUpdateRequest
from app.monitoring.services.alert_service import _infer_severity
from app.monitoring.services.deduplication_service import AlertDeduplicationService
from app.monitoring.services.job_runner import run_monitoring_cycle

# The package re-exports the APIRouter under the module's name.
admin_router = sys.modules["app.monitoring.routers.admin_router"]

BASE = "http://test/api/v1/monitoring"
NOW = datetime.now(tz=UTC)
RSI = {"rule_type": "rsi_threshold", "threshold": 70, "direction": "above"}


@pytest_asyncio.fixture(autouse=True, loop_scope="function")
async def dispose_engine_pool():
    yield
    await engine.dispose()


def _rule(ticker: str, parameters: dict | None = None, **kw) -> MonitoringRule:
    params = parameters or RSI
    return MonitoringRule(
        user_id=kw.pop("user_id", uuid4()),
        name=kw.pop("name", "p7"),
        ticker=ticker,
        rule_type=params["rule_type"],
        parameters=params,
        cooldown_minutes=kw.pop("cooldown_minutes", 60),
    )


async def _cleanup(rule_ids, run_ids=()):
    async with SessionLocal() as session, session.begin():
        await session.execute(delete(Alert).where(Alert.rule_id.in_(rule_ids)))
        if run_ids:
            # The cycle also evaluates rules other tests left active.
            await session.execute(delete(Alert).where(Alert.run_id.in_(run_ids)))
        await session.execute(
            delete(MonitoringRuleState).where(MonitoringRuleState.rule_id.in_(rule_ids))
        )
        await session.execute(delete(MonitoringRule).where(MonitoringRule.id.in_(rule_ids)))
        if run_ids:
            await session.execute(delete(MonitoringRun).where(MonitoringRun.id.in_(run_ids)))


def _market(ticker: str) -> MarketDataPoint:
    return MarketDataPoint(
        ticker=ticker, date=date(2026, 12, 3), open=10, high=11, low=9, close=10,
        volume=1000, updated_at=NOW,
    )


def _signals(ticker: str, rsi: float = 80.0) -> TechnicalSignals:
    return TechnicalSignals(
        ticker=ticker, date=date(2026, 12, 3), rsi=rsi, sma_20=10, sma_50=10,
        atr=0.3, composite_score=50, calculated_at=NOW,
    )


async def _run_cycle_with_data(rsi: float = 80.0) -> None:
    with (
        patch(
            "app.monitoring.services.job_runner.market_data_repository.get_latest_market_data",
            AsyncMock(side_effect=lambda t, session=None: _market(t)),
        ),
        patch(
            "app.monitoring.services.job_runner.market_data_repository.get_latest_signals",
            AsyncMock(side_effect=lambda t, session=None: _signals(t, rsi)),
        ),
    ):
        await run_monitoring_cycle(SessionLocal)


async def _latest_run() -> MonitoringRun:
    async with SessionLocal() as session:
        return await session.scalar(
            select(MonitoringRun).order_by(MonitoringRun.started_at.desc()).limit(1)
        )


# ── Validation ─────────────────────────────────────────────────────────


def test_bare_ticker_is_stored_like_market_data():
    """A rule on "comi" was saved as "COMI" and skipped forever: data uses COMI.CA."""
    req = RuleCreateRequest(name="n", ticker=" comi ", parameters=RSI)
    assert req.ticker == "COMI.CA"
    with pytest.raises(ValidationError):
        RuleCreateRequest(name="n", ticker="CO MI", parameters=RSI)


def test_ma_period_must_be_20_or_50():
    """ma_period 30 was accepted and silently evaluated against SMA 50."""
    bad = {"rule_type": "price_ma_cross", "ma_period": 30, "direction": "above"}
    with pytest.raises(ValidationError):
        RuleCreateRequest(name="n", ticker="COMI", parameters=bad)
    ok = {**bad, "ma_period": 50}
    assert RuleCreateRequest(name="n", ticker="COMI", parameters=ok).parameters.ma_period == 50


def test_cooldown_is_capped_at_one_week():
    """A 10-year cooldown was accepted and silenced the rule for good."""
    with pytest.raises(ValidationError):
        RuleCreateRequest(name="n", ticker="COMI", parameters=RSI, cooldown_minutes=10081)
    with pytest.raises(ValidationError):
        RuleUpdateRequest(cooldown_minutes=5_256_000)
    assert RuleCreateRequest(name="n", ticker="COMI", parameters=RSI, cooldown_minutes=10080)


# ── Severity ───────────────────────────────────────────────────────────


def test_severity_follows_the_rule_direction():
    """RSI 60 on a "below 99" rule was INFO: 60/99 < 1.5. It is 39 points past."""
    below = _rule("X.CA", {"rule_type": "rsi_threshold", "threshold": 99, "direction": "below"})
    result = EvaluationResult(triggered=True, reason="r", current_value=60, threshold_value=99)
    assert _infer_severity(result, below) == "CRITICAL"
    near = EvaluationResult(triggered=True, reason="r", current_value=27, threshold_value=30)
    below.parameters = {**below.parameters, "threshold": 30}
    assert _infer_severity(near, below) == "INFO"

    vol = _rule("X.CA", {"rule_type": "volatility_threshold", "atr_pct_threshold": 4})
    assert _infer_severity(
        EvaluationResult(triggered=True, reason="r", current_value=5, threshold_value=4), vol
    ) == "WARNING"

    cross = _rule("X.CA", {"rule_type": "price_ma_cross", "ma_period": 20, "direction": "below"})
    assert _infer_severity(
        EvaluationResult(triggered=True, reason="r", current_value=9, threshold_value=10), cross
    ) == "WARNING"


# ── Deduplication, state and API (database) ────────────────────────────


@pytest.mark.asyncio
async def test_acknowledged_alert_does_not_hold_the_cooldown():
    """Spec 5.4: only unacknowledged alerts count toward the cooldown."""
    async with SessionLocal() as session, session.begin():
        rule = _rule("P7DEDUP.CA", cooldown_minutes=1440)
        session.add(rule)
        await session.flush()
        alert = Alert(
            rule_id=rule.id, user_id=rule.user_id, ticker=rule.ticker,
            alert_type=rule.rule_type, severity="INFO", reason="r", evidence={},
        )
        session.add(alert)
        await session.flush()
        assert await AlertDeduplicationService.is_duplicate(session, rule)
        alert.acknowledged_at = datetime.now(tz=UTC)
        await session.flush()
        assert not await AlertDeduplicationService.is_duplicate(session, rule)
        rule_id = rule.id
    await _cleanup([rule_id])


@pytest.mark.asyncio
async def test_changing_parameters_clears_the_saved_state():
    """Editing an RSI rule into a score rule kept last_value=RSI 60 as the
    "previous score", so the next run reported a fake 14-point drop."""
    user = uuid4()
    async with SessionLocal() as session, session.begin():
        rule = _rule("P7STATE.CA", user_id=user)
        session.add(rule)
        await session.flush()
        await state_repository.upsert_state(
            session, rule.id, last_value=60.4, state_data={"data_date": "2026-12-03"}
        )
        rule_id = rule.id

    async with SessionLocal() as session, session.begin():
        await rule_repository.update_rule(
            session, rule_id, user, RuleUpdateRequest(name="renamed", parameters=RSI)
        )
        assert await state_repository.get_state(session, rule_id) is not None, (
            "same parameters keep the state"
        )
        score = {"rule_type": "score_change", "delta_threshold": 5}
        updated = await rule_repository.update_rule(
            session, rule_id, user, RuleUpdateRequest(parameters=score)
        )
        assert updated.rule_type == "score_change"

    async with SessionLocal() as session:
        assert await session.get(MonitoringRuleState, rule_id) is None
    await _cleanup([rule_id])


@pytest.mark.asyncio
async def test_alert_read_route_and_bare_ticker_filters():
    """GET /alerts/{id} was missing (404), and ?ticker=TMGH found nothing for TMGH.CA."""
    owner, other = str(uuid4()), str(uuid4())
    async with SessionLocal() as session, session.begin():
        rule = _rule("P7API.CA", user_id=owner)
        session.add(rule)
        await session.flush()
        alert = Alert(
            rule_id=rule.id, user_id=rule.user_id, ticker=rule.ticker,
            alert_type=rule.rule_type, severity="INFO", reason="r", evidence={"rsi": 80},
        )
        session.add(alert)
        await session.flush()
        rule_id, alert_id = rule.id, alert.id

    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=BASE
        ) as client:
            mine = await client.get(f"/alerts/{alert_id}", headers={"X-User-ID": owner})
            assert mine.status_code == 200
            assert mine.json()["evidence"] == {"rsi": 80}
            theirs = await client.get(f"/alerts/{alert_id}", headers={"X-User-ID": other})
            assert theirs.status_code == 404

            alerts = await client.get(
                "/alerts", params={"ticker": "p7api"}, headers={"X-User-ID": owner}
            )
            assert [a["id"] for a in alerts.json()] == [str(alert_id)]
            rules = await client.get(
                "/rules", params={"ticker": "P7API"}, headers={"X-User-ID": owner}
            )
            assert [r["id"] for r in rules.json()] == [str(rule_id)]
    finally:
        await _cleanup([rule_id])


# ── Runner ─────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_rule_is_not_rechecked_on_data_it_has_already_seen():
    """A second run on the same session's data (Run now twice, or a holiday
    where the last bar is fetched again) re-alerted once the cooldown ended."""
    async with SessionLocal() as session, session.begin():
        rule = _rule("P7SAME.CA", cooldown_minutes=1)
        session.add(rule)
        await session.flush()
        rule_id = rule.id

    runs = []
    try:
        await _run_cycle_with_data()
        runs.append((await _latest_run()).id)
        async with SessionLocal() as session, session.begin():
            # Acknowledge and back-date: neither the cooldown nor the daily
            # index would stop a second alert now.
            await session.execute(
                text(
                    "UPDATE alerts SET acknowledged_at = now(), "
                    "created_at = now() - interval '2 days' WHERE rule_id = :r"
                ),
                {"r": str(rule_id)},
            )
        await _run_cycle_with_data()
        second = await _latest_run()
        runs.append(second.id)
        async with SessionLocal() as session:
            count = await session.scalar(
                select(text("count(*)")).select_from(Alert).where(Alert.rule_id == rule_id)
            )
        assert count == 1
        assert second.rules_skipped >= 1
    finally:
        await _cleanup([rule_id], runs)


@pytest.mark.asyncio
async def test_database_error_in_one_rule_does_not_sink_the_run():
    """A DB error aborted the shared transaction: later rules failed and the
    run record could not be saved."""
    async with SessionLocal() as session, session.begin():
        broken = _rule("P7AAA.CA", name="broken")
        healthy = _rule("P7ZZZ.CA", name="healthy")
        session.add_all([broken, healthy])
        await session.flush()
        broken_id, healthy_id = broken.id, healthy.id

    real_get_state = state_repository.get_state

    async def get_state(session, rule_id):
        if rule_id == broken_id:
            await session.execute(text("SELECT * FROM table_that_does_not_exist"))
        return await real_get_state(session, rule_id)

    runs = []
    try:
        with patch(
            "app.monitoring.services.job_runner.state_repository.get_state", get_state
        ):
            await _run_cycle_with_data()
        run = await _latest_run()
        runs.append(run.id)
        assert run.status == "completed"
        assert run.rules_errored >= 1
        async with SessionLocal() as session:
            alert = await session.scalar(select(Alert).where(Alert.rule_id == healthy_id))
        assert alert is not None
    finally:
        await _cleanup([broken_id, healthy_id], runs)


@pytest.mark.asyncio
async def test_second_trigger_while_running_gets_409():
    """The second "Run now" returned 202 and the advisory lock skipped it silently."""
    blocker = asyncio.Event()

    async def slow_cycle(_factory):
        await blocker.wait()

    with patch.object(admin_router, "run_monitoring_cycle", slow_cycle):
        app.dependency_overrides[admin_router.require_admin] = lambda: uuid4()
        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url=BASE
            ) as client:
                assert (await client.post("/admin/run")).status_code == 202
                second = await client.post("/admin/run")
                assert second.status_code == 409
                blocker.set()
                await asyncio.sleep(0)
                await asyncio.gather(*admin_router._background_runs)
                assert (await client.post("/admin/run")).status_code == 202
                await asyncio.gather(*admin_router._background_runs)
        finally:
            blocker.set()
            app.dependency_overrides.pop(admin_router.require_admin, None)
