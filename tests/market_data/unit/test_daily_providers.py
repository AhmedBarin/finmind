from __future__ import annotations

import json
from datetime import date

import httpx
import pytest

from app.market_data.daily_providers import (
    EgxBffClient,
    TradingViewDailyFetcher,
    daily_quote_to_history,
)
from app.market_data.fetcher import EodhdFetcher


@pytest.mark.asyncio
async def test_tradingview_daily_fetcher_parses_quotes_and_skips_invalid() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content.decode())
        assert payload["symbols"]["tickers"] == ["EGX:COMI", "EGX:VLMR"]
        return httpx.Response(
            200,
            json={
                "totalCount": 2,
                "data": [
                    {
                        "s": "EGX:COMI",
                        # 1796630400 -> 2026-12-07T08:00:00Z (10:00 Cairo)
                        "d": ["COMI", 125.5, 127.4, 124.91, 126.89, 1880867, 1796630400],
                    },
                    {
                        "s": "EGX:VLMR",
                        # Invalid negative price should be skipped
                        "d": ["VLMR", -1.0, 0.644, 0.642, 0.643, 119270, 1796630400],
                    },
                ],
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        quotes = await TradingViewDailyFetcher(client=client).fetch_batch(
            ["COMI.CA", "VLMR.CA"]
        )

    assert list(quotes.keys()) == ["COMI.CA"]
    quote = quotes["COMI.CA"]
    assert quote.session_date == date(2026, 12, 7)
    assert quote.close == 126.89
    assert quote.volume == 1880867
    history = daily_quote_to_history(quote)
    assert history.source == "tradingview"
    assert list(history.prices.columns) == [
        "Open",
        "High",
        "Low",
        "Close",
        "Adj Close",
        "Volume",
        "Dividends",
        "Stock Splits",
    ]


@pytest.mark.asyncio
async def test_egx_bff_client_parses_market_watch_and_prefers_writetime() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers.get("x-egx-bff-request") == "1"
        assert request.url.path.endswith("/market-watch")
        return httpx.Response(
            200,
            json={
                "data": {
                    "data": [
                        {
                            "reuters": "VLMR.CA",
                            "openPrice": 0.642,
                            "high": 0.644,
                            "low": 0.642,
                            "closePrice": 0.643,
                            "lastPrice": 0.643,
                            "volume": 119270,
                            "lastTradeDate": "2026-12-06T00:00:00",
                            "writeTime": "202612071535",
                        },
                        {
                            "reuters": "OTHER.CA",
                            "openPrice": 10.0,
                            "high": 10.5,
                            "low": 9.8,
                            "closePrice": 10.2,
                            "volume": 500,
                            "writeTime": "202612071535",
                        },
                    ],
                    "totalCount": 2,
                },
                "success": True,
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        quotes = await EgxBffClient(client=client).fetch_batch(["VLMR.CA"])

    assert list(quotes.keys()) == ["VLMR.CA"]
    q = quotes["VLMR.CA"]
    assert q.session_date == date(2026, 12, 7)
    assert q.close == 0.643
    assert q.volume == 119270
    assert q.source == "egx_bff"


@pytest.mark.asyncio
async def test_egx_bff_client_parses_market_status_open_and_closed() -> None:
    statuses = iter(["Open", "Closed"])
    statuses_ar = iter(["مفتوح", "مغلق"])

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "data": {
                    "status": next(statuses),
                    "status_Ar": next(statuses_ar),
                    "statusDate": "2026-12-07T11:15:00",
                },
                "success": True,
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        egx = EgxBffClient(client=client)
        open_snap = await egx.fetch_market_status()
        closed_snap = await egx.fetch_market_status()

    assert open_snap.is_open is True
    assert open_snap.status == "Open"
    assert open_snap.status_ar == "مفتوح"
    assert closed_snap.is_open is False
    assert closed_snap.status == "Closed"
    assert closed_snap.status_ar == "مغلق"


@pytest.mark.asyncio
async def test_eodhd_fetch_latest_eod_date_makes_single_eod_call() -> None:
    called_paths: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        called_paths.append(request.url.path)
        return httpx.Response(
            200,
            json=[
                {"date": "2026-12-04"},
                {"date": "2026-12-06"},
            ],
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        latest = await EodhdFetcher(token="test-token", client=client).fetch_latest_eod_date(
            "COMI.CA"
        )

    assert called_paths == ["/api/eod/COMI.EGX"]
    assert latest == date(2026, 12, 6)


@pytest.mark.asyncio
async def test_egx_bff_client_parses_index_series_and_merges_live_index() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/index-data")
        assert request.url.params["indexName"] == "CASE30"
        assert request.url.params["interval"] == "400"
        return httpx.Response(
            200,
            json={
                "data": {
                    "liveIndex": {
                        "indexDay": "2026-12-07T00:00:00",
                        "indexClose": 51325.31,
                    },
                    "intervalIndex": [
                        {"indexDay": "2026-12-06T00:00:00", "indexClose": 50810.82},
                        {"indexDay": "bad-date", "indexClose": 50000.0},
                        {"indexDay": "2026-12-03T00:00:00", "indexClose": 50909.88},
                    ],
                },
                "success": True,
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        points = await EgxBffClient(client=client).fetch_index_series("CASE30", interval=400)

    assert points == [
        (date(2026, 12, 3), 50909.88),
        (date(2026, 12, 6), 50810.82),
        (date(2026, 12, 7), 51325.31),
    ]
