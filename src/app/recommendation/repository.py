"""Persistence and read queries for recommendation audit records."""

from __future__ import annotations

from datetime import date
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.recommendation.models import RecommendationLog
from app.recommendation.schemas import RecommendationResult


async def save_recommendation_log(
    session: AsyncSession,
    *,
    user_id: UUID,
    result: RecommendationResult,
) -> RecommendationLog:
    """Persist one result; transaction commit/rollback belongs to the caller."""
    row = RecommendationLog(
        user_id=user_id,
        ticker=result.ticker,
        trading_date=result.trading_date,
        snapshot_id=result.snapshot_id,
        config_version=result.config_version,
        decision=result.decision.value,
        blockers=list(result.reasons),
        confidence=result.confidence.value,
    )
    session.add(row)
    await session.flush()
    return row


async def get_recommendation_history(
    session: AsyncSession,
    *,
    user_id: UUID,
    ticker: str | None = None,
    limit: int = 50,
) -> list[RecommendationLog]:
    """Read a user's recent recommendation log rows, optionally by ticker."""
    if limit < 1 or limit > 500:
        raise ValueError("limit must be between 1 and 500")

    statement = select(RecommendationLog).where(RecommendationLog.user_id == user_id)
    if ticker is not None:
        normalized_ticker = ticker.strip().upper()
        if not normalized_ticker:
            raise ValueError("ticker must not be empty")
        statement = statement.where(RecommendationLog.ticker == normalized_ticker)
    statement = statement.order_by(
        RecommendationLog.created_at.desc(), RecommendationLog.id.desc()
    ).limit(limit)
    result = await session.scalars(statement)
    return list(result.all())


async def find_matching_recommendation_logs(
    session: AsyncSession,
    *,
    user_id: UUID,
    ticker: str,
    trading_date: date | None,
    snapshot_id: UUID | None,
    config_version: str,
    decision: str,
    confidence: str,
) -> list[RecommendationLog]:
    """Find a user's log rows with exactly these recorded fields, at any age."""
    statement = select(RecommendationLog).where(
        RecommendationLog.user_id == user_id,
        RecommendationLog.ticker == ticker.strip().upper(),
        RecommendationLog.trading_date.is_(None)
        if trading_date is None
        else RecommendationLog.trading_date == trading_date,
        RecommendationLog.snapshot_id.is_(None)
        if snapshot_id is None
        else RecommendationLog.snapshot_id == snapshot_id,
        RecommendationLog.config_version == config_version,
        RecommendationLog.decision == decision,
        RecommendationLog.confidence == confidence,
    )
    result = await session.scalars(statement)
    return list(result.all())


async def get_recommendation_by_id(
    session: AsyncSession,
    *,
    user_id: UUID,
    recommendation_id: UUID,
) -> RecommendationLog | None:
    """Read an audit row only when it belongs to the requesting user."""
    statement = select(RecommendationLog).where(
        RecommendationLog.id == recommendation_id,
        RecommendationLog.user_id == user_id,
    )
    return await session.scalar(statement)
