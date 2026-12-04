"""Fetch and save maximum available price history for every EGX30 ticker.

Run from the repository root with::

    uv run python scripts/backfill_market_data.py
"""

from __future__ import annotations

import asyncio
import sys

from app.db.session import SessionLocal, engine
from app.market_data.jobs import run_market_data_backfill
from app.technical_analysis.config import EGX30_TICKERS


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
