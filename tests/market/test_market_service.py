from datetime import date, datetime

import pytest

from app.market import service as market_service
from app.market.service import (
    equal_weight_index,
    get_egx_market_status,
    summarize_closes,
    symbol_for,
)
from app.market_data.daily_providers import MarketStatusSnapshot


def test_symbol_strips_egx_suffix() -> None:
    assert symbol_for("comi.ca") == "COMI"
    assert symbol_for("ETEL") == "ETEL"


def test_summarize_closes_reports_change_and_freshness() -> None:
    points = [(date(2026, 12, 1), 100.0), (date(2026, 12, 2), 110.0)]
    universe = [date(2026, 12, 1), date(2026, 12, 2), date(2026, 12, 3)]

    summary = summarize_closes(points, universe_dates=universe, spark_sessions=1)

    assert summary["last_close"] == 110.0
    assert summary["prev_close"] == 100.0
    assert summary["change_pct"] == 10.0
    assert summary["last_price_date"] == date(2026, 12, 2)
    assert summary["sessions_behind"] == 1
    assert summary["closes"] == [110.0]


def test_summarize_closes_without_prices() -> None:
    summary = summarize_closes([], universe_dates=[date(2026, 12, 3)])
    assert summary["last_close"] is None
    assert summary["sessions_behind"] is None
    assert summary["closes"] == []


def test_summarize_closes_single_point_has_no_change() -> None:
    summary = summarize_closes([(date(2026, 12, 3), 5.0)], universe_dates=[date(2026, 12, 3)])
    assert summary["prev_close"] is None
    assert summary["change_pct"] is None
    assert summary["sessions_behind"] == 0


def test_equal_weight_index_rebases_each_ticker_and_averages() -> None:
    d1, d2 = date(2026, 12, 1), date(2026, 12, 2)
    closes = {"A.CA": [(d1, 10.0), (d2, 12.0)], "B.CA": [(d1, 50.0), (d2, 40.0)]}

    dates, values = equal_weight_index(closes, base=100.0)

    assert dates == [d1, d2]
    # A +20%, B -20% -> average unchanged.
    assert values == [100.0, 100.0]


def test_equal_weight_index_skips_gaps_and_late_joiners() -> None:
    d1, d2, d3 = date(2026, 12, 1), date(2026, 12, 2), date(2026, 12, 3)
    closes = {"A.CA": [(d1, 10.0), (d2, 11.0), (d3, 12.0)], "B.CA": [(d2, 20.0), (d3, 30.0)]}

    dates, values = equal_weight_index(closes, base=100.0)

    assert dates == [d1, d2, d3]
    assert values[0] == 100.0  # only A
    assert values[1] == 105.0  # A 1.1, B joins at 1.0
    assert values[2] == 135.0  # A 1.2, B 1.5


def test_equal_weight_index_uses_only_the_last_sessions() -> None:
    days = [date(2026, 11, d) for d in range(1, 6)]
    closes = {"A.CA": [(d, float(i + 1)) for i, d in enumerate(days)]}

    dates, values = equal_weight_index(closes, sessions=2, base=100.0)

    assert dates == days[-2:]
    assert values == [100.0, 125.0]


def test_equal_weight_index_empty() -> None:
    assert equal_weight_index({}) == ([], [])


@pytest.mark.asyncio
async def test_get_egx_market_status_caches_and_handles_failures(monkeypatch) -> None:
    monkeypatch.setattr(market_service, "_market_status_cache", None)
    calls = 0

    class FakeClient:
        def __init__(self, **_kwargs) -> None:
            pass

        async def fetch_market_status(self) -> MarketStatusSnapshot:
            nonlocal calls
            calls += 1
            if calls == 1:
                return MarketStatusSnapshot(
                    status="Open",
                    status_ar="مفتوح",
                    status_date=datetime(2026, 12, 7, 11, 0),
                    is_open=True,
                )
            raise RuntimeError("EGX unreachable")

    monkeypatch.setattr(market_service, "EgxBffClient", FakeClient)

    first = await get_egx_market_status(force_refresh=True)
    assert first is not None
    assert first.is_open is True
    assert first.status_ar == "مفتوح"

    # Subsequent failure falls back to the cached status rather than crashing.
    second = await get_egx_market_status(force_refresh=True)
    assert second is not None
    assert second.status == "Open"


@pytest.mark.asyncio
async def test_get_official_egx30_index_caches_and_handles_failures(monkeypatch) -> None:
    monkeypatch.setattr(market_service, "_official_index_cache", None)
    calls = 0

    class FakeClient:
        def __init__(self, **_kwargs) -> None:
            pass

        async def fetch_index_series(
            self, index_name: str = "CASE30", *, interval: int = 400
        ) -> list[tuple[date, float]]:
            nonlocal calls
            calls += 1
            assert index_name == "CASE30"
            assert interval == 400
            if calls == 1:
                return [
                    (date(2026, 12, 6), 50810.82),
                    (date(2026, 12, 7), 51325.31),
                ]
            raise RuntimeError("EGX unreachable")

    monkeypatch.setattr(market_service, "EgxBffClient", FakeClient)

    first = await market_service.get_official_egx30_index(force_refresh=True)
    assert first == [
        (date(2026, 12, 6), 50810.82),
        (date(2026, 12, 7), 51325.31),
    ]

    # Subsequent failure falls back to cached series rather than crashing.
    second = await market_service.get_official_egx30_index(force_refresh=True)
    assert second == first
