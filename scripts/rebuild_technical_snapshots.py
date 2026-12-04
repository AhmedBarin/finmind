"""Rebuild latest technical snapshots from prices already stored in PostgreSQL.

Run from the repository root with::

    uv run python scripts/rebuild_technical_snapshots.py

This does not fetch prices. It recalculates the newest snapshot for each EGX30
ticker using the current market-data quality rules, then refreshes liquidity
ranks for each resulting snapshot date.
"""

from __future__ import annotations

import asyncio
import sys
from datetime import date, datetime
from zoneinfo import ZoneInfo

from app.core.config import settings
from app.db.session import SessionLocal, engine
from app.market_data.repository import get_latest_stock_price
from app.technical_analysis.config import EGX30_TICKERS
from app.technical_analysis.liquidity_ranker import rank_egx30_snapshots
from app.technical_analysis.snapshot_service import calculate_and_persist_snapshot

_CAIRO = ZoneInfo("Africa/Cairo")


async def rebuild() -> int:
    as_of_date = datetime.now(_CAIRO).date()
    snapshot_dates: set[date] = set()
    rebuilt_tickers = 0
    failures = 0

    try:
        for ticker in EGX30_TICKERS:
            try:
                async with SessionLocal() as session, session.begin():
                    latest_price = await get_latest_stock_price(session, ticker)
                    if latest_price is None:
                        print(f"{ticker}: SKIPPED — no saved price history")
                        continue
                    snapshot = await calculate_and_persist_snapshot(
                        session,
                        ticker,
                        as_of_date,
                    )
                    rebuilt_tickers += 1
                    snapshot_dates.add(snapshot.date)
                    print(
                        f"{ticker}: date={snapshot.date} "
                        f"quality={snapshot.data_quality_status} "
                        f"warnings={list(snapshot.quality_flags or [])}"
                    )
            except Exception as exc:
                failures += 1
                print(f"{ticker}: FAILED — {exc}")

        for snapshot_date in sorted(snapshot_dates):
            try:
                async with SessionLocal() as session, session.begin():
                    report = await rank_egx30_snapshots(
                        session,
                        snapshot_date,
                        include_non_valid=settings.allow_non_valid_recommendation_data,
                    )
                    print(
                        f"Liquidity ranks {snapshot_date}: "
                        f"{len(report.ranked_tickers)} ranked, "
                        f"{len(report.unavailable_tickers)} unavailable"
                    )
            except Exception as exc:
                failures += 1
                print(f"Liquidity ranks {snapshot_date}: FAILED — {exc}")

        print(
            f"Snapshot rebuild complete: {rebuilt_tickers} tickers across "
            f"{len(snapshot_dates)} dates, "
            f"{failures} failures. Run recommendation evaluation in the UI next."
        )
        return 1 if failures else 0
    finally:
        await engine.dispose()


def main() -> None:
    status = asyncio.run(
        rebuild(),
        loop_factory=asyncio.SelectorEventLoop if sys.platform == "win32" else None,
    )
    raise SystemExit(status)


if __name__ == "__main__":
    main()
