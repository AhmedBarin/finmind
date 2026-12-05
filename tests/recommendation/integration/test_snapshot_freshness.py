"""Phase 5 regression: a snapshot saved as valid goes stale when data stops.

Quality was only judged when the snapshot was made. If ingestion stopped,
the last valid snapshot stayed recommendable indefinitely.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, date, datetime
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import SessionLocal, engine
from app.market_data.models import EGXMarketHoliday
from app.recommendation.decision import evaluate_decision
from app.recommendation.inputs import load_recommendation_inputs, sessions_after
from app.recommendation.schemas import RecommendationDecision
from app.technical_analysis.models import TechnicalSnapshot

# Thursday; far from dates other tests use.
_SNAPSHOT_DAY = date(2032, 3, 4)


@pytest_asyncio.fixture
async def db_session() -> AsyncIterator[AsyncSession]:
    try:
        async with SessionLocal() as session:
            transaction = await session.begin()
            try:
                yield session
            finally:
                await transaction.rollback()
    finally:
        await engine.dispose()


async def _valid_snapshot(session: AsyncSession, ticker: str) -> None:
    session.add(
        TechnicalSnapshot(
            ticker=ticker,
            date=_SNAPSHOT_DAY,
            calculated_at=datetime(2032, 3, 4, 16, tzinfo=UTC),
            config_version="technical-v1",
            input_hash=uuid4().hex * 2,
            data_quality_status="valid",
            indicators={"liquidity_rank_pct": 90.0, "atr_pct_percentile_1y": 40.0},
            scores={"family_scores": {}},
            quality_flags=[],
            input_data={},
        )
    )
    await session.flush()


@pytest.mark.asyncio
async def test_sessions_after_skips_weekends_and_known_holidays(
    db_session: AsyncSession,
) -> None:
    # Fri 5 and Sat 6 are the EGX weekend; Sun 7 to Wed 10 are sessions.
    assert await sessions_after(db_session, _SNAPSHOT_DAY, date(2032, 3, 6)) == 0
    assert await sessions_after(db_session, _SNAPSHOT_DAY, date(2032, 3, 7)) == 1
    assert await sessions_after(db_session, _SNAPSHOT_DAY, date(2032, 3, 10)) == 4
    db_session.add(
        EGXMarketHoliday(
            holiday_date=date(2032, 3, 8),
            holiday_name="test holiday",
            announcement_url="https://www.egx.com.eg/en/test",
        )
    )
    await db_session.flush()
    assert await sessions_after(db_session, _SNAPSHOT_DAY, date(2032, 3, 10)) == 3


@pytest.mark.asyncio
async def test_old_valid_snapshot_is_reported_stale(db_session: AsyncSession) -> None:
    ticker = f"F{uuid4().hex[:6].upper()}.CA"
    await _valid_snapshot(db_session, ticker)
    user_id = uuid4()

    # One session later (the evening job has not run yet): still usable.
    fresh = await load_recommendation_inputs(
        db_session, user_id=user_id, ticker=ticker, as_of=date(2032, 3, 7)
    )
    # Two sessions later: stale.
    stale = await load_recommendation_inputs(
        db_session, user_id=user_id, ticker=ticker, as_of=date(2032, 3, 8)
    )

    assert fresh.snapshot is not None
    assert fresh.snapshot_status == "valid"
    assert stale.snapshot is None
    assert stale.snapshot_status == "stale"


@pytest.mark.asyncio
async def test_bare_symbol_finds_the_stored_ca_snapshot(db_session: AsyncSession) -> None:
    """Chat and explanations pass ``COMI``; snapshots are stored as ``COMI.CA``."""
    base = f"B{uuid4().hex[:6].upper()}"
    await _valid_snapshot(db_session, f"{base}.CA")

    loaded = await load_recommendation_inputs(
        db_session, user_id=uuid4(), ticker=base.lower(), as_of=_SNAPSHOT_DAY
    )

    assert loaded.ticker == f"{base}.CA"
    assert loaded.snapshot is not None
    # No profile: the engine explains that, not "no valid snapshot".
    assert evaluate_decision(loaded).decision == RecommendationDecision.NO_RECOMMENDATION
    assert evaluate_decision(loaded).reasons == ("active_profile_missing",)
