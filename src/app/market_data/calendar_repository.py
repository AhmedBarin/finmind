"""Persistence for explicitly verified EGX calendar data.

Stock Q&A tools call only the read path. The write helper is intended for a
separate operator/import process that has checked official EGX announcements.
"""

from __future__ import annotations

from datetime import date
from typing import Iterable

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.market_data.calendar import (
    OfficialEGXHoliday,
    VerifiedEGXCalendar,
    get_verified_egx_calendar,
)
from app.market_data.models import EGXCalendarCoverage, EGXMarketHoliday


async def record_verified_egx_calendar(
    session: AsyncSession,
    *,
    coverage_start: date,
    verified_through: date,
    verification_reference_url: str,
    holidays: Iterable[OfficialEGXHoliday],
) -> None:
    """Store a verified interval and its officially announced closure dates.

    The caller must verify that every EGX closure inside the interval is
    represented. This method validates that references point to the official
    EGX HTTPS domain and leaves commit/rollback to the caller.
    """
    supplied_holidays = tuple(holidays)
    VerifiedEGXCalendar(
        coverage_start=coverage_start,
        verified_through=verified_through,
        verification_reference_urls=(verification_reference_url,),
        holidays=supplied_holidays,
    )
    statement = pg_insert(EGXCalendarCoverage).values(
        coverage_start=coverage_start,
        verified_through=verified_through,
        verification_reference_url=verification_reference_url,
    )
    statement = statement.on_conflict_do_update(
        constraint="uq_egx_calendar_coverage_start",
        set_={
            "verified_through": func.greatest(
                EGXCalendarCoverage.verified_through,
                statement.excluded.verified_through,
            ),
            "verification_reference_url": statement.excluded.verification_reference_url,
            "verified_at": func.now(),
        },
        where=statement.excluded.verified_through
        >= EGXCalendarCoverage.verified_through,
    )
    await session.execute(statement)

    for holiday in supplied_holidays:
        holiday_statement = pg_insert(EGXMarketHoliday).values(
            holiday_date=holiday.holiday_date,
            holiday_name=holiday.holiday_name,
            announcement_url=holiday.announcement_url,
        )
        holiday_statement = holiday_statement.on_conflict_do_update(
            index_elements=[EGXMarketHoliday.holiday_date],
            set_={
                "holiday_name": holiday_statement.excluded.holiday_name,
                "announcement_url": holiday_statement.excluded.announcement_url,
            },
        )
        await session.execute(holiday_statement)


async def read_verified_egx_calendar(
    session: AsyncSession,
    start_date: date,
    end_date: date,
) -> VerifiedEGXCalendar | None:
    """Public repository entry point used by freshness tools."""
    return await get_verified_egx_calendar(session, start_date, end_date)


AUTO_HOLIDAY_NAME = "EGX market closure (auto-detected)"
AUTO_HOLIDAY_REFERENCE_URL = "https://beta.egx.com.eg/api/bff/egx/market-watch"


async def record_auto_detected_holiday(
    session: AsyncSession,
    holiday_date: date,
) -> bool:
    """Record a non-trading EGX closure without overwriting official entries.

    Returns ``True`` when a new holiday row was inserted.
    """
    statement = (
        pg_insert(EGXMarketHoliday)
        .values(
            holiday_date=holiday_date,
            holiday_name=AUTO_HOLIDAY_NAME,
            announcement_url=AUTO_HOLIDAY_REFERENCE_URL,
        )
        .on_conflict_do_nothing(index_elements=[EGXMarketHoliday.holiday_date])
        .returning(EGXMarketHoliday.holiday_date)
    )
    inserted = await session.scalar(statement)
    return inserted is not None


async def remove_auto_detected_holiday(
    session: AsyncSession,
    session_dates: Iterable[date],
) -> int:
    """Delete auto-detected holiday rows when real prices arrive for those dates."""
    dates = sorted(set(session_dates))
    if not dates:
        return 0
    statement = delete(EGXMarketHoliday).where(
        EGXMarketHoliday.holiday_date.in_(dates),
        EGXMarketHoliday.holiday_name == AUTO_HOLIDAY_NAME,
    )
    result = await session.execute(statement)
    return int(result.rowcount or 0)


async def list_holiday_dates(
    session: AsyncSession,
    start_date: date,
    end_date: date,
) -> set[date]:
    """Return known EGX holiday dates inside ``[start_date, end_date]``."""
    if end_date < start_date:
        return set()
    rows = await session.scalars(
        select(EGXMarketHoliday.holiday_date).where(
            EGXMarketHoliday.holiday_date >= start_date,
            EGXMarketHoliday.holiday_date <= end_date,
        )
    )
    return set(rows.all())
