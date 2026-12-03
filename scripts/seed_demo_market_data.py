"""Seed a local database with synthetic EGX30 prices for UI development and tests.

Usage::

    uv run python scripts/seed_demo_market_data.py --yes

The prices are generated, not real. Every row is stored with
``source='demo-synthetic'`` so it is easy to find and delete. The script runs
the real ingestion pipeline (``run_market_data_job``) with a synthetic fetcher,
so quality checks, technical snapshots and EGX30 liquidity ranks are produced
exactly as they would be for fetched data. It then builds snapshots for the
last ``--history-days`` sessions so snapshot history and comparison have data.

One ticker (``--stale-ticker``, default JUFO.CA) stops a few sessions early so
the UI can show how stale data is handled.

Never run this against a database that holds real market data.
"""

from __future__ import annotations

import argparse
import asyncio
import math
import random
import sys
import zlib
from datetime import date, timedelta

import pandas as pd
from sqlalchemy import func, select

from app.companies.seed import seed_companies
from app.db.session import SessionLocal, engine
from app.market_data.config import EGX_TRADING_WEEKDAYS
from app.market_data.fetcher import FetchedPriceHistory
from app.market_data.jobs import run_market_data_job
from app.market_data.models import StockPrice
from app.technical_analysis.config import EGX30_TICKERS
from app.technical_analysis.liquidity_ranker import rank_egx30_snapshots
from app.technical_analysis.snapshot_service import calculate_and_persist_snapshot

DEMO_SOURCE = "demo-synthetic"


def trading_sessions(end: date, count: int) -> list[date]:
    """Return the last ``count`` Sunday–Thursday sessions up to ``end``."""
    sessions: list[date] = []
    day = end
    while len(sessions) < count:
        if day.weekday() in EGX_TRADING_WEEKDAYS:
            sessions.append(day)
        day -= timedelta(days=1)
    return sorted(sessions)


def synthetic_frame(ticker: str, sessions: list[date], seed: int) -> pd.DataFrame:
    """Random-walk OHLCV with a per-ticker drift, volatility and volume level."""
    rng = random.Random(seed)
    price = rng.uniform(8, 120)
    drift = rng.uniform(-0.0012, 0.0018)
    vol = rng.uniform(0.008, 0.03)
    base_volume = rng.uniform(2e5, 6e6)
    rows = []
    for day in sessions:
        change = drift + rng.gauss(0, vol)
        change = max(-0.09, min(0.09, change))
        open_ = price
        close = max(0.5, price * (1 + change))
        high = max(open_, close) * (1 + abs(rng.gauss(0, vol / 2)))
        low = min(open_, close) * (1 - abs(rng.gauss(0, vol / 2)))
        volume = int(base_volume * math.exp(rng.gauss(0, 0.35)))
        rows.append(
            {
                "Date": pd.Timestamp(day),
                "Open": round(open_, 4),
                "High": round(high, 4),
                "Low": round(low, 4),
                "Close": round(close, 4),
                "Adj Close": round(close, 4),
                "Volume": volume,
                "Dividends": 0.0,
                "Stock Splits": 0.0,
            }
        )
        price = close
    return pd.DataFrame(rows).set_index("Date")


class SyntheticPriceFetcher:
    """PriceFetcher that returns deterministic generated history."""

    def __init__(self, end: date, sessions: int, stale_ticker: str | None) -> None:
        self._end = end
        self._sessions = sessions
        self._stale = stale_ticker

    async def fetch(self, ticker: str, *, period: str) -> FetchedPriceHistory:
        sessions = trading_sessions(self._end, self._sessions)
        if ticker == self._stale:
            sessions = sessions[:-4]
        seed = zlib.crc32(ticker.encode())
        return FetchedPriceHistory(
            ticker=ticker, source=DEMO_SOURCE, prices=synthetic_frame(ticker, sessions, seed)
        )


async def seed(end: date, sessions: int, history_days: int, stale_ticker: str) -> None:
    async with SessionLocal() as session:
        real_rows = await session.scalar(
            select(func.count()).select_from(StockPrice).where(StockPrice.source != DEMO_SOURCE)
        )
    if real_rows:
        raise SystemExit(
            f"Refusing to seed: stock_prices already has {real_rows} non-demo rows."
        )

    companies, aliases = await seed_companies()
    print(f"Companies added: {companies}, aliases added: {aliases}")

    fetcher = SyntheticPriceFetcher(end, sessions, stale_ticker)
    results = await run_market_data_job(
        SessionLocal, EGX30_TICKERS, period="max", fetcher=fetcher
    )
    failed = [r for r in results if r.error]
    print(f"Ingested {len(results) - len(failed)} tickers, {len(failed)} failed")
    for r in failed:
        print(f"  {r.ticker}: {r.error}")

    # Snapshot history for the last few sessions, ranked per date.
    for day in trading_sessions(end, history_days)[:-1]:
        async with SessionLocal() as session, session.begin():
            for ticker in EGX30_TICKERS:
                await calculate_and_persist_snapshot(session, ticker, day)
        async with SessionLocal() as session, session.begin():
            await rank_egx30_snapshots(session, day)
    print(f"Built snapshot history for {history_days} sessions ending {end}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--yes", action="store_true", help="Confirm writing demo data")
    parser.add_argument("--end", type=date.fromisoformat, default=date.today())
    parser.add_argument("--sessions", type=int, default=320)
    parser.add_argument("--history-days", type=int, default=10)
    parser.add_argument("--stale-ticker", default="JUFO.CA")
    args = parser.parse_args()
    if not args.yes:
        sys.exit("This writes synthetic prices. Re-run with --yes to confirm.")

    end = args.end
    while end.weekday() not in EGX_TRADING_WEEKDAYS:
        end -= timedelta(days=1)

    async def run() -> None:
        try:
            await seed(end, args.sessions, args.history_days, args.stale_ticker.upper())
        finally:
            await engine.dispose()

    asyncio.run(run())


if __name__ == "__main__":
    main()
