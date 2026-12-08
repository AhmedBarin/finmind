from datetime import date, datetime
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI

import app.market.router as market_router
from app.market.schemas import (
    MarketIndexRead,
    MarketOverviewRead,
    MarketStatusRead,
    MarketStockRead,
)
from app.technical_analysis.dependencies import get_technical_session


def _app() -> FastAPI:
    app = FastAPI()
    app.include_router(market_router.router)

    async def fake_session():
        yield object()

    app.dependency_overrides[get_technical_session] = fake_session
    return app


def _overview() -> MarketOverviewRead:
    return MarketOverviewRead(
        as_of=date(2026, 12, 3),
        universe="EGX30",
        universe_version="egx30-v1",
        count=1,
        stocks=[MarketStockRead(ticker="COMI.CA", symbol="COMI", last_close=100.0)],
        index=MarketIndexRead(label="test", base=100.0, dates=[date(2026, 12, 3)], values=[100.0]),
        market_status=MarketStatusRead(
            status="Closed",
            status_ar="مغلق",
            status_date=datetime(2026, 12, 7, 15, 0),
            is_open=False,
        ),
    )


@pytest.mark.asyncio
async def test_overview_requires_authentication() -> None:
    transport = httpx.ASGITransport(app=_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/api/v1/market/overview")
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_overview_returns_service_payload(monkeypatch) -> None:
    async def fake_build(_session):
        return _overview()

    monkeypatch.setattr(market_router, "build_market_overview", fake_build)
    transport = httpx.ASGITransport(app=_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get(
            "/api/v1/market/overview", headers={"X-User-ID": str(uuid4())}
        )
    assert response.status_code == 200
    body = response.json()
    assert body["as_of"] == "2026-12-03"
    assert body["stocks"][0]["symbol"] == "COMI"
    assert body["index"]["values"] == [100.0]
    assert body["market_status"]["status"] == "Closed"
    assert body["market_status"]["status_ar"] == "مغلق"
    assert body["market_status"]["is_open"] is False
