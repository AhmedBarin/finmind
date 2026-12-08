"""Daily Cairo-time scheduler for market-data refreshes."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.session import SessionLocal
from app.market_data.fetcher import (
    EodhdFetcher,
    FallbackPriceFetcher,
    PriceFetcher,
    YahooFinanceFetcher,
)
from app.market_data.jobs import run_daily_market_data_ingestion

logger = logging.getLogger(__name__)
CAIRO_TZ = ZoneInfo("Africa/Cairo")
MARKET_DATA_HOUR = 15
MARKET_DATA_MINUTE = 45
scheduler = AsyncIOScheduler(timezone=CAIRO_TZ)


def start_market_data_scheduler(
    tickers: Sequence[str],
    *,
    session_factory: async_sessionmaker[AsyncSession] = SessionLocal,
    fetcher: PriceFetcher | None = None,
) -> None:
    """Schedule the daily fetch on EGX trading days (Sun–Thu) at 15:45 Cairo time.

    Runs 45 minutes before the 16:30 monitoring cycle so daily prices, technical
    snapshots, and EGX30 liquidity ranks are ready before alerts evaluate.
    """
    if not tickers:
        raise ValueError("at least one ticker is required to start the scheduler")
    if scheduler.running:
        return

    scheduler.add_job(
        run_daily_market_data_ingestion,
        trigger="cron",
        day_of_week="sun,mon,tue,wed,thu",
        hour=MARKET_DATA_HOUR,
        minute=MARKET_DATA_MINUTE,
        timezone=CAIRO_TZ,
        id="market_data_daily_ingestion",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
        args=[session_factory, tuple(tickers)],
        kwargs={
            "fetcher": fetcher
            or FallbackPriceFetcher(
                YahooFinanceFetcher(), EodhdFetcher(), prefer_latest=True
            )
        },
    )
    scheduler.start()
    logger.info("Market-data ingestion scheduled Sun-Thu at 15:45 Cairo time.")


def stop_market_data_scheduler() -> None:
    """Stop the scheduler if it is running."""
    if scheduler.running:
        scheduler.shutdown(wait=False)
        logger.info("Market-data scheduler stopped.")
