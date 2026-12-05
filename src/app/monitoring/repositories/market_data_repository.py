"""Market-data repository – read-only adapter.

Reads from the shared ``stock_prices`` and ``technical_snapshots`` tables
(owned by TM3) and maps to the monitoring schemas.
"""

from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.market_data.models import StockPrice
from app.monitoring.schemas.market_data import MarketDataPoint, TechnicalSignals
from app.technical_analysis.models import TechnicalSnapshot

logger = logging.getLogger(__name__)


async def get_latest_market_data(
    ticker: str,
    session: AsyncSession | None = None,
) -> MarketDataPoint | None:
    """Return the most recent daily OHLCV row for *ticker*.

    When ``session`` is None the function returns None (backwards compat
    with tests that don't supply a session).
    """
    if session is None:
        try:
            from app.db.session import SessionLocal

            async with SessionLocal() as local_session:
                return await get_latest_market_data(ticker, session=local_session)
        except (SQLAlchemyError, OSError):
            return None

    ticker_upper = ticker.strip().upper()
    stmt = (
        select(StockPrice)
        .where(StockPrice.ticker.in_(_ticker_candidates(ticker_upper)))
        .order_by(StockPrice.date.desc())
        .limit(1)
    )
    row = await session.scalar(stmt)
    if row is None:
        return None

    return MarketDataPoint(
        ticker=row.ticker,
        date=row.date,
        open=float(row.adj_open) if row.adj_open is not None else 0.0,
        high=float(row.adj_high) if row.adj_high is not None else 0.0,
        low=float(row.adj_low) if row.adj_low is not None else 0.0,
        close=float(row.adj_close) if row.adj_close is not None else 0.0,
        volume=row.volume or 0,
        updated_at=row.updated_at,
    )


async def get_latest_signals(
    ticker: str,
    session: AsyncSession | None = None,
) -> TechnicalSignals | None:
    """Return the most recent technical-signal row for *ticker*.

    Maps ``setup_score`` → ``composite_score`` for the monitoring contract.
    When ``session`` is None the function returns None (backwards compat).
    """
    if session is None:
        try:
            from app.db.session import SessionLocal

            async with SessionLocal() as local_session:
                return await get_latest_signals(ticker, session=local_session)
        except (SQLAlchemyError, OSError):
            return None

    ticker_upper = ticker.strip().upper()
    stmt = (
        select(TechnicalSnapshot)
        .where(TechnicalSnapshot.ticker.in_(_ticker_candidates(ticker_upper)))
        .order_by(
            TechnicalSnapshot.date.desc(),
            TechnicalSnapshot.calculated_at.desc(),
        )
        .limit(1)
    )
    row = await session.scalar(stmt)
    if row is None:
        return None

    return TechnicalSignals(
        ticker=row.ticker,
        date=row.date,
        rsi=row.rsi,
        sma_20=row.sma_20,
        sma_50=row.sma_50,
        atr=row.atr,
        composite_score=row.setup_score,
        calculated_at=row.calculated_at,
    )


def _ticker_candidates(ticker: str) -> tuple[str, ...]:
    """Rules saved before tickers were normalised may hold ``COMI``; data uses ``COMI.CA``."""
    return (ticker,) if "." in ticker else (ticker, f"{ticker}.CA")
