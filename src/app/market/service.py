"""Market overview queries and pure summary helpers."""

from __future__ import annotations

import asyncio
from collections.abc import Iterable, Mapping, Sequence
from datetime import date, timedelta
from decimal import Decimal
import logging
import os
from time import monotonic

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.companies.models import Company
from app.market.schemas import (
    MarketIndexRead,
    MarketOverviewRead,
    MarketSnapshotSummary,
    MarketStatusRead,
    MarketStockRead,
)
from app.market_data.daily_providers import EgxBffClient
from app.market_data.models import StockPrice
from app.technical_analysis.config import EGX30_TICKERS, EGX30_UNIVERSE_VERSION
from app.technical_analysis.models import TechnicalSnapshot

INDEX_SESSIONS = 250
SPARK_SESSIONS = 60
INDEX_BASE = 100.0
INDEX_LABEL = "FinMind EGX30 universe, equal-weight (base 100)"
OFFICIAL_INDEX_LABEL = "EGX30 official index"
# Calendar days of prices to read: comfortably more than INDEX_SESSIONS sessions.
_PRICE_LOOKBACK_DAYS = 420
_MARKET_STATUS_TTL_SECONDS = 60.0
_OFFICIAL_INDEX_TTL_SECONDS = 300.0

logger = logging.getLogger(__name__)
_market_status_cache: tuple[float, MarketStatusRead] | None = None
_official_index_cache: tuple[float, list[PricePoint]] | None = None

PricePoint = tuple[date, float]


async def get_egx_market_status(*, force_refresh: bool = False) -> MarketStatusRead | None:
    """Return cached live EGX market status (Open/Closed), or None when unavailable."""
    global _market_status_cache

    if os.environ.get("PYTEST_CURRENT_TEST") and not force_refresh:
        return None

    now = monotonic()
    if (
        not force_refresh
        and _market_status_cache is not None
        and now - _market_status_cache[0] < _MARKET_STATUS_TTL_SECONDS
    ):
        return _market_status_cache[1]

    try:
        snapshot = await EgxBffClient(timeout_seconds=4.0).fetch_market_status()
        status = MarketStatusRead(
            status=snapshot.status,
            status_ar=snapshot.status_ar,
            status_date=snapshot.status_date,
            is_open=snapshot.is_open,
            source=snapshot.source,
        )
        _market_status_cache = (now, status)
        return status
    except Exception as exc:
        logger.warning("Failed to fetch live EGX market status: %s", exc)
        return _market_status_cache[1] if _market_status_cache is not None else None


async def get_official_egx30_index(
    *, force_refresh: bool = False
) -> list[PricePoint] | None:
    """Return cached official EGX30 daily closes, or None when unavailable."""
    global _official_index_cache

    if os.environ.get("PYTEST_CURRENT_TEST") and not force_refresh:
        return None

    now = monotonic()
    if (
        not force_refresh
        and _official_index_cache is not None
        and now - _official_index_cache[0] < _OFFICIAL_INDEX_TTL_SECONDS
    ):
        return _official_index_cache[1]

    try:
        points = await EgxBffClient(timeout_seconds=6.0).fetch_index_series(
            "CASE30", interval=400
        )
        trimmed = points[-INDEX_SESSIONS:]
        if len(trimmed) < 2:
            raise RuntimeError("EGX BFF index-data returned fewer than 2 points")
        _official_index_cache = (now, trimmed)
        return trimmed
    except Exception as exc:
        logger.warning("Failed to fetch official EGX30 index: %s", exc)
        return _official_index_cache[1] if _official_index_cache is not None else None


def symbol_for(ticker: str) -> str:
    """``COMI.CA`` -> ``COMI`` (the companies table stores bare EGX codes)."""
    return ticker.strip().upper().removesuffix(".CA")


def summarize_closes(
    points: Sequence[PricePoint],
    *,
    universe_dates: Sequence[date],
    spark_sessions: int = SPARK_SESSIONS,
) -> dict[str, object]:
    """Latest close, previous close, % change, freshness and a sparkline tail.

    ``points`` must be sorted by date. ``sessions_behind`` counts universe
    trading dates after the ticker's last close, so a ticker that missed the
    last two sessions reports 2.
    """
    if not points:
        return {
            "last_close": None,
            "prev_close": None,
            "change_pct": None,
            "last_price_date": None,
            "sessions_behind": None,
            "closes": [],
        }
    last_date, last_close = points[-1]
    prev_close = points[-2][1] if len(points) > 1 else None
    change_pct = (
        (last_close / prev_close - 1.0) * 100.0
        if prev_close not in (None, 0)
        else None
    )
    behind = sum(1 for d in universe_dates if d > last_date)
    return {
        "last_close": round(last_close, 4),
        "prev_close": round(prev_close, 4) if prev_close is not None else None,
        "change_pct": round(change_pct, 4) if change_pct is not None else None,
        "last_price_date": last_date,
        "sessions_behind": behind,
        "closes": [round(v, 4) for _, v in points[-spark_sessions:]],
    }


def equal_weight_index(
    closes_by_ticker: Mapping[str, Sequence[PricePoint]],
    *,
    sessions: int = INDEX_SESSIONS,
    base: float = INDEX_BASE,
) -> tuple[list[date], list[float]]:
    """Average of each ticker's close rebased to its first close in the window.

    The window is the last ``sessions`` dates on which any ticker traded. A
    ticker joins from its first close inside the window and is skipped on
    dates it has no close, so gaps never pull the average to zero.
    """
    all_dates = sorted({d for pts in closes_by_ticker.values() for d, _ in pts})
    window = all_dates[-sessions:]
    if not window:
        return [], []
    start = window[0]
    lookup: dict[str, dict[date, float]] = {}
    first: dict[str, float] = {}
    for ticker, pts in closes_by_ticker.items():
        inside = [(d, v) for d, v in pts if d >= start and v > 0]
        if not inside:
            continue
        lookup[ticker] = dict(inside)
        first[ticker] = inside[0][1]

    dates: list[date] = []
    values: list[float] = []
    for day in window:
        ratios = [
            lookup[t][day] / first[t] for t in lookup if day in lookup[t]
        ]
        if ratios:
            dates.append(day)
            values.append(round(base * sum(ratios) / len(ratios), 4))
    return dates, values


def _close(row: StockPrice) -> float | None:
    value: Decimal | None = row.adj_close if row.adj_close is not None else row.raw_close
    return float(value) if value is not None else None


def _snapshot_summary(snapshot: TechnicalSnapshot | None) -> MarketSnapshotSummary | None:
    if snapshot is None:
        return None
    indicators = snapshot.indicators or {}
    atr_pctl = indicators.get("atr_pct_percentile_1y")
    return MarketSnapshotSummary(
        id=snapshot.id,
        date=snapshot.date,
        data_quality_status=snapshot.data_quality_status,
        setup_score=snapshot.setup_score,
        regime=snapshot.regime,
        risk_label=snapshot.risk_label,
        rsi=snapshot.rsi,
        liquidity_rank_pct=indicators.get("liquidity_rank_pct"),
        atr_percentile=atr_pctl if isinstance(atr_pctl, (int, float)) else None,
    )


async def _latest_snapshots(
    session: AsyncSession, tickers: Iterable[str]
) -> dict[str, TechnicalSnapshot]:
    statement = (
        select(TechnicalSnapshot)
        .where(TechnicalSnapshot.ticker.in_(list(tickers)))
        .order_by(
            TechnicalSnapshot.ticker,
            TechnicalSnapshot.date.desc(),
            TechnicalSnapshot.calculated_at.desc(),
        )
        .distinct(TechnicalSnapshot.ticker)
    )
    rows = await session.scalars(statement)
    return {row.ticker: row for row in rows}


async def build_market_overview(
    session: AsyncSession,
    *,
    tickers: Sequence[str] = EGX30_TICKERS,
    universe_version: str = EGX30_UNIVERSE_VERSION,
) -> MarketOverviewRead:
    """Read prices, companies and snapshots for the universe in three queries."""
    keys = [t.strip().upper() for t in tickers]

    newest = await session.scalar(
        select(StockPrice.date)
        .where(StockPrice.ticker.in_(keys))
        .order_by(StockPrice.date.desc())
        .limit(1)
    )
    closes: dict[str, list[PricePoint]] = {t: [] for t in keys}
    if newest is not None:
        rows = await session.scalars(
            select(StockPrice)
            .where(
                StockPrice.ticker.in_(keys),
                StockPrice.date >= newest - timedelta(days=_PRICE_LOOKBACK_DAYS),
            )
            .order_by(StockPrice.ticker, StockPrice.date)
        )
        for row in rows:
            value = _close(row)
            if value is not None:
                closes[row.ticker].append((row.date, value))

    universe_dates = sorted({d for pts in closes.values() for d, _ in pts})
    companies = {
        c.ticker: c
        for c in await session.scalars(
            select(Company).where(
                Company.exchange == "EGX",
                Company.ticker.in_([symbol_for(t) for t in keys]),
            )
        )
    }
    snapshots = await _latest_snapshots(session, keys)

    stocks: list[MarketStockRead] = []
    for ticker in keys:
        company = companies.get(symbol_for(ticker))
        stocks.append(
            MarketStockRead(
                ticker=ticker,
                symbol=symbol_for(ticker),
                name_en=company.name_en if company else None,
                name_ar=company.name_ar if company else None,
                sector=company.sector if company else None,
                snapshot=_snapshot_summary(snapshots.get(ticker)),
                **summarize_closes(closes[ticker], universe_dates=universe_dates),
            )
        )

    official_points, market_status = await asyncio.gather(
        get_official_egx30_index(),
        get_egx_market_status(),
    )
    if official_points:
        index = MarketIndexRead(
            label=OFFICIAL_INDEX_LABEL,
            base=official_points[0][1],
            dates=[d for d, _ in official_points],
            values=[v for _, v in official_points],
            is_official=True,
            source="egx_bff",
        )
    else:
        index_dates, index_values = equal_weight_index(closes)
        index = MarketIndexRead(
            label=INDEX_LABEL,
            base=INDEX_BASE,
            dates=index_dates,
            values=index_values,
            is_official=False,
            source="equal_weight",
        )
    return MarketOverviewRead(
        as_of=newest,
        universe="EGX30",
        universe_version=universe_version,
        count=len(stocks),
        stocks=stocks,
        index=index,
        market_status=market_status,
    )
