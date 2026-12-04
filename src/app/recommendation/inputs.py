"""Read-only adapters for Recommendation Engine source data."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.companies.models import Company
from app.core.config import settings
from app.core.tickers import normalize_egx_ticker
from app.investor.repository import get_active_profile_payload
from app.market_data.config import EGX_TRADING_WEEKDAYS
from app.market_data.models import EGXMarketHoliday
from app.recommendation.schemas import RecommendationInputs
from app.technical_analysis.repository import get_latest_snapshot
from app.technical_analysis.schemas import TechnicalSnapshotRead

_CAIRO = ZoneInfo("Africa/Cairo")
# Spec: a last price older than one trading session is stale.
MAX_SESSIONS_BEHIND = 1


def today_cairo() -> date:
    return datetime.now(_CAIRO).date()


async def sessions_after(session: AsyncSession, start: date, end: date) -> int:
    """Count EGX weekday sessions in ``(start, end]``, minus known holidays."""
    if end <= start:
        return 0
    days = [
        start + timedelta(days=offset)
        for offset in range(1, (end - start).days + 1)
    ]
    weekdays = {day for day in days if day.weekday() in EGX_TRADING_WEEKDAYS}
    if not weekdays:
        return 0
    holidays = set(
        (
            await session.scalars(
                select(EGXMarketHoliday.holiday_date).where(
                    EGXMarketHoliday.holiday_date > start,
                    EGXMarketHoliday.holiday_date <= end,
                )
            )
        ).all()
    )
    return len(weekdays - holidays)


async def load_recommendation_inputs(
    session: AsyncSession,
    *,
    user_id: UUID,
    ticker: str,
    as_of: date | None = None,
) -> RecommendationInputs:
    """Load the active profile and newest snapshot, without writes.

    News is intentionally not read. The caller receives missing profile or
    a non-valid newest snapshot as ``None`` so the decision layer can return a
    clear result. An older valid snapshot must not hide a newer stale/invalid one.

    A bare symbol (``COMI``) is read as ``COMI.CA``, the stored form. A
    snapshot saved as valid is reported as ``stale`` once more than one EGX
    session has passed since its date (judged against ``as_of``, default today
    in Cairo): quality is otherwise only judged when the snapshot is made, so
    a stopped ingestion job would keep old data recommendable forever.
    """
    if not ticker.strip():
        raise ValueError("ticker must not be empty")
    normalized_ticker = normalize_egx_ticker(ticker)

    profile = await get_active_profile_payload(session, user_id)
    snapshot_record = await get_latest_snapshot(session, normalized_ticker)
    snapshot_status = (
        snapshot_record.data_quality_status if snapshot_record is not None else None
    )
    if snapshot_record is not None and snapshot_status == "valid":
        behind = await sessions_after(
            session, snapshot_record.date, as_of or today_cairo()
        )
        if behind > MAX_SESSIONS_BEHIND:
            snapshot_status = "stale"
    include_non_valid = settings.allow_non_valid_recommendation_data
    snapshot = (
        TechnicalSnapshotRead.model_validate(snapshot_record)
        if snapshot_record is not None
        and (snapshot_status == "valid" or include_non_valid)
        else None
    )
    company_ticker = normalized_ticker.removesuffix(".CA")
    company = await session.scalar(
        select(Company).where(
            Company.exchange == "EGX",
            Company.ticker == company_ticker,
            Company.is_active.is_(True),
        )
    )
    liquidity_rank_pct = (
        snapshot.indicators.get("liquidity_rank_pct") if snapshot is not None else None
    )

    return RecommendationInputs(
        user_id=user_id,
        ticker=normalized_ticker,
        profile=profile,
        snapshot=snapshot,
        snapshot_status=snapshot_status,
        allow_non_valid_snapshot=include_non_valid,
        sector=company.sector if company is not None else None,
        liquidity_rank_pct=liquidity_rank_pct,
    )
