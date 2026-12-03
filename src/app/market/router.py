"""Market overview API: one call that powers the Home and Markets screens."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.market.schemas import MarketOverviewRead
from app.market.service import build_market_overview
from app.monitoring.dependencies import get_current_user_id
from app.technical_analysis.dependencies import get_technical_session

router = APIRouter(
    prefix="/api/v1/market",
    tags=["market"],
    dependencies=[Depends(get_current_user_id)],
)

SessionDep = Annotated[AsyncSession, Depends(get_technical_session)]


@router.get("/overview", response_model=MarketOverviewRead)
async def read_market_overview(session: SessionDep) -> MarketOverviewRead:
    """Latest close, change, freshness and newest snapshot for each EGX30 ticker.

    Also returns an equal-weight index of the universe computed from stored
    closes. It is labelled as such and is not the official EGX30 index.
    """
    return await build_market_overview(session)
