"""Fetch and save maximum available price history for every EGX30 ticker.

Run from the repository root with::

    uv run python scripts/backfill_market_data.py
"""

from __future__ import annotations

import asyncio
import sys
from collections import Counter

from app.core.config import settings
from app.db.session import SessionLocal, engine
from app.market_data.jobs import run_market_data_backfill
from app.market_data.repository import get_latest_stock_price
from app.technical_analysis.config import EGX30_TICKERS
from app.technical_analysis.liquidity_ranker import rank_egx30_snapshots
from app.technical_analysis.snapshot_service import calculate_and_persist_snapshot


async def backfill() -> int:
    try:
        results = await run_market_data_backfill(SessionLocal, EGX30_TICKERS)
        failures = 0
        for result in results:
            if result.error or result.ingestion is None:
                failures += 1
                print(f"{result.ticker}: FAILED — {result.error or 'no result'}")
                continue
            report = result.ingestion
            total = report.inserted + report.updated + report.unchanged
            if total == 0:
                failures += 1
                print(f"{result.ticker}: NO DATA returned by {report.source}")
                continue
            print(
                f"{result.ticker}: source={report.source} "
                f"inserted={report.inserted} updated={report.updated} "
                f"unchanged={report.unchanged}"
            )

        # A price can be unchanged while its snapshot is missing or outdated.
        # Always rebuild each ticker's newest snapshot after a full backfill.
        latest_dates = []
        quality_counts: Counter[str] = Counter()
        for ticker in EGX30_TICKERS:
            async with SessionLocal() as session:
                latest_price = await get_latest_stock_price(session, ticker)
            if latest_price is None:
                print(f"{ticker}: no saved price history; snapshot skipped")
                continue
            async with SessionLocal() as session, session.begin():
                snapshot = await calculate_and_persist_snapshot(
                    session, ticker, latest_price.date
                )
            latest_dates.append(snapshot.date)
            quality_counts[snapshot.data_quality_status] += 1

        print(f"Latest snapshots rebuilt: {dict(quality_counts)}")
        for as_of_date in sorted(set(latest_dates)):
            async with SessionLocal() as session, session.begin():
                ranks = await rank_egx30_snapshots(
                    session,
                    as_of_date,
                    include_non_valid=settings.allow_non_valid_recommendation_data,
                )
            print(
                f"Liquidity ranks {as_of_date}: ranked={len(ranks.ranked_tickers)} "
                f"unavailable={len(ranks.unavailable_tickers)}"
            )

        print(f"Historical backfill complete: {len(results) - failures}/{len(results)} tickers returned data.")
        return 1 if failures else 0
    finally:
        await engine.dispose()


def main() -> None:
    run = backfill()
    status = asyncio.run(
        run,
        loop_factory=asyncio.SelectorEventLoop if sys.platform == "win32" else None,
    )
    raise SystemExit(status)


if __name__ == "__main__":
    main()
