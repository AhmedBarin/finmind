"""Contracts for the market overview endpoint."""

from __future__ import annotations

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, Field


class MarketStatusRead(BaseModel):
    """Live EGX trading session state from Official EGX BFF."""

    status: str
    status_ar: str | None = None
    status_date: datetime | None = None
    is_open: bool
    source: str = "egx_bff"


class MarketSnapshotSummary(BaseModel):
    """The newest stored technical snapshot for a ticker, whatever its status."""

    id: UUID
    date: date
    data_quality_status: str
    setup_score: float | None = None
    regime: str | None = None
    risk_label: str | None = None
    rsi: float | None = None
    liquidity_rank_pct: float | None = None
    atr_percentile: float | None = None


class MarketStockRead(BaseModel):
    """One universe ticker with its latest close and freshness."""

    ticker: str
    symbol: str
    name_en: str | None = None
    name_ar: str | None = None
    sector: str | None = None
    last_close: float | None = None
    prev_close: float | None = None
    change_pct: float | None = None
    last_price_date: date | None = None
    sessions_behind: int | None = Field(
        default=None,
        description="Universe trading dates after this ticker's last close.",
    )
    closes: list[float] = Field(default_factory=list)
    snapshot: MarketSnapshotSummary | None = None


class MarketIndexRead(BaseModel):
    """Equal-weight index of the universe, rebased to ``base`` on the first date.

    This is computed from stored closes. It is not the official EGX30 index.
    """

    label: str
    base: float
    dates: list[date] = Field(default_factory=list)
    values: list[float] = Field(default_factory=list)


class MarketOverviewRead(BaseModel):
    as_of: date | None
    universe: str
    universe_version: str
    count: int
    stocks: list[MarketStockRead]
    index: MarketIndexRead
    market_status: MarketStatusRead | None = None
