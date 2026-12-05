"""Phase 3 regressions: snapshot quality on real-shaped price history.

Real EGX history spans 20+ years, includes market holidays (no EGX holidays
are configured) and old crash-day moves. Judging all of it flagged every real
ticker, so no stock ever got a recommendation or a liquidity rank.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import date, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import SessionLocal, engine
from app.market_data.models import StockPrice
from app.technical_analysis.snapshot_service import calculate_and_persist_snapshot

# Far from dates other tests use, so their rows don't change the market calendar.
_START = date(2031, 1, 5)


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


def _weekday_sessions(count: int) -> list[date]:
    days: list[date] = []
    current = _START
    while len(days) < count:
        if current.weekday() in {6, 0, 1, 2, 3}:  # Sunday-Thursday
            days.append(current)
        current += timedelta(days=1)
    return days


def _rows(
    ticker: str, sessions: list[date], *, jump_at: int | None = None
) -> list[StockPrice]:
    rows = []
    for index, day in enumerate(sessions):
        close = Decimal(f"{20 + index * 0.01 + (index % 5) * 0.05:.6f}")
        if jump_at is not None and index == jump_at:
            close *= Decimal("1.3")  # one-day +30% spike with no corporate action
        rows.append(
            StockPrice(
                ticker=ticker,
                date=day,
                raw_open=close,
                raw_high=close * Decimal("1.01"),
                raw_low=close * Decimal("0.99"),
                raw_close=close,
                adj_open=close,
                adj_high=close * Decimal("1.01"),
                adj_low=close * Decimal("0.99"),
                adj_close=close,
                volume=100_000 + index,
                dividends=Decimal(0),
                stock_splits=Decimal(0),
                source="phase3-quality-test",
            )
        )
    return rows


def _ticker() -> str:
    return f"Q{uuid4().hex[:8]}.CA".upper()


@pytest.mark.asyncio
async def test_holidays_and_old_jumps_do_not_flag_a_long_history(
    db_session: AsyncSession,
) -> None:
    all_days = _weekday_sessions(700)
    # Three weekday market holidays inside the 300-session window: no ticker
    # trades on them.
    holidays = {all_days[-50], all_days[-120], all_days[-121]}
    sessions = [day for day in all_days if day not in holidays]
    first, second = _ticker(), _ticker()
    # An old spike 500+ sessions back, well outside the calculation window.
    db_session.add_all(_rows(first, sessions, jump_at=20))
    db_session.add_all(_rows(second, sessions))
    await db_session.flush()

    snapshot = await calculate_and_persist_snapshot(db_session, first, sessions[-1])

    assert snapshot.data_quality_status == "valid", snapshot.quality_flags
    assert "missing_sessions" not in snapshot.quality_flags
    assert "unexplained_price_jump" not in snapshot.quality_flags
    assert snapshot.input_data["history_session_count"] == len(sessions)
    assert snapshot.input_data["calculation_window_sessions"] == 300


@pytest.mark.asyncio
async def test_a_day_other_tickers_traded_is_still_a_missing_session(
    db_session: AsyncSession,
) -> None:
    sessions = _weekday_sessions(320)
    gapped, other = _ticker(), _ticker()
    db_session.add_all(_rows(gapped, [d for d in sessions if d != sessions[-30]]))
    db_session.add_all(_rows(other, sessions))
    await db_session.flush()

    snapshot = await calculate_and_persist_snapshot(db_session, gapped, sessions[-1])

    # Missing sessions remain diagnostic (non-blocking) per market_data.quality,
    # while still being recorded for the day other tickers traded.
    assert snapshot.data_quality_status == "valid"
    assert "missing_sessions" in snapshot.quality_flags
    assert snapshot.input_data["data_quality"]["missing_sessions"] == [
        f"{sessions[-30].isoformat()}T00:00:00"
    ]


@pytest.mark.asyncio
async def test_a_jump_inside_the_calculation_window_is_still_recorded(
    db_session: AsyncSession,
) -> None:
    sessions = _weekday_sessions(320)
    ticker = _ticker()
    db_session.add_all(_rows(ticker, sessions, jump_at=len(sessions) - 40))
    await db_session.flush()

    snapshot = await calculate_and_persist_snapshot(db_session, ticker, sessions[-1])

    assert snapshot.data_quality_status == "valid"
    assert "unexplained_price_jump" in snapshot.quality_flags
