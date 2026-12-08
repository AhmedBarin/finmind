from __future__ import annotations

from datetime import date, datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

from app.market_data import jobs
from app.market_data.daily_providers import DailyQuote
from app.market_data.fetcher import FetchedPriceHistory
from app.market_data.ingestion import IngestionReport


@pytest.mark.asyncio
async def test_recalculate_updates_existing_snapshots_from_first_change(
    monkeypatch,
) -> None:
    recalculated: list[tuple[str, date, date]] = []

    async def fake_latest(_session, ticker):
        assert ticker == "COMI.CA"
        return SimpleNamespace(date=date(2026, 1, 8))

    async def fake_history(_session, ticker, *, start_date, end_date):
        assert ticker == "COMI.CA"
        assert start_date == date(2026, 1, 5)
        assert end_date == date(2026, 1, 8)
        # Repository returns newest first; the job should recalculate chronologically.
        return [
            SimpleNamespace(date=date(2026, 1, 8)),
            SimpleNamespace(date=date(2026, 1, 6)),
        ]

    async def fake_calculate(_session, ticker, snapshot_date):
        recalculated.append((ticker, snapshot_date, snapshot_date))

    monkeypatch.setattr(jobs, "get_latest_stock_price", fake_latest)
    monkeypatch.setattr(jobs, "get_snapshot_history", fake_history)
    monkeypatch.setattr(jobs, "calculate_and_persist_snapshot", fake_calculate)

    dates = await jobs._recalculate_affected_snapshots(
        object(), "COMI.CA", date(2026, 1, 5)
    )

    assert dates == (date(2026, 1, 6), date(2026, 1, 8))
    assert recalculated == [
        ("COMI.CA", date(2026, 1, 6), date(2026, 1, 6)),
        ("COMI.CA", date(2026, 1, 8), date(2026, 1, 8)),
    ]


@pytest.mark.asyncio
async def test_job_rejects_unknown_period_before_fetching() -> None:
    with pytest.raises(ValueError, match="period"):
        await jobs.run_market_data_job(object(), ["COMI.CA"], period="5y")


@pytest.mark.asyncio
async def test_full_egx30_job_ranks_after_all_ticker_snapshots(monkeypatch) -> None:
    as_of_date = date(2026, 11, 16)
    tickers = ("AAA.CA", "BBB.CA")
    monkeypatch.setattr(jobs, "EGX30_TICKERS", tickers)
    ranked: list[date] = []

    class Context:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_exc_info):
            return None

    class FakeSession:
        def begin(self):
            return Context()

    class FakeSessionFactory:
        def __call__(self):
            return ContextWithSession()

    class ContextWithSession(Context):
        async def __aenter__(self):
            return FakeSession()

    class FakeFetcher:
        async def fetch(self, ticker: str, *, period: str) -> FetchedPriceHistory:
            assert period == "1mo"
            return FetchedPriceHistory(
                ticker=ticker,
                source="test",
                prices=pd.DataFrame(),
            )

    async def fake_ingest(_session, history):
        return IngestionReport(
            ticker=history.ticker,
            source=history.source,
            inserted=1,
            updated=0,
            unchanged=0,
            changed_dates=(as_of_date,),
        )

    async def fake_recalculate(_session, ticker, _earliest_date):
        return (as_of_date,)

    async def fake_rank(_session, requested_date, **_kwargs):
        ranked.append(requested_date)
        return SimpleNamespace(ranked_tickers=tickers, unavailable_tickers=())

    async def fake_latest_price(_session, _ticker):
        # Tickers already have stored history, so the job stays incremental.
        return SimpleNamespace(date=as_of_date)

    monkeypatch.setattr(jobs, "get_latest_stock_price", fake_latest_price)
    monkeypatch.setattr(jobs, "ingest_price_history", fake_ingest)
    monkeypatch.setattr(jobs, "_recalculate_affected_snapshots", fake_recalculate)
    monkeypatch.setattr(jobs, "rank_egx30_snapshots", fake_rank)

    results = await jobs.run_market_data_job(
        FakeSessionFactory(),
        tickers,
        period="1mo",
        fetcher=FakeFetcher(),
    )

    assert len(results) == 2
    assert ranked == [as_of_date]


@pytest.mark.asyncio
async def test_job_loads_full_history_for_ticker_without_stored_prices(monkeypatch) -> None:
    requested_periods: dict[str, str] = {}

    class Context:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_exc_info):
            return None

    class FakeSession:
        def begin(self):
            return Context()

    class ContextWithSession(Context):
        async def __aenter__(self):
            return FakeSession()

    class FakeFetcher:
        async def fetch(self, ticker: str, *, period: str) -> FetchedPriceHistory:
            requested_periods[ticker] = period
            return FetchedPriceHistory(ticker=ticker, source="test", prices=pd.DataFrame())

    async def fake_latest_price(_session, ticker):
        return None if ticker == "NEW.CA" else SimpleNamespace(date=date(2026, 11, 16))

    async def fake_ingest(_session, history):
        return IngestionReport(
            ticker=history.ticker,
            source=history.source,
            inserted=0,
            updated=0,
            unchanged=0,
            changed_dates=(),
        )

    monkeypatch.setattr(jobs, "get_latest_stock_price", fake_latest_price)
    monkeypatch.setattr(jobs, "ingest_price_history", fake_ingest)

    await jobs.run_market_data_job(
        lambda: ContextWithSession(),
        ("NEW.CA", "OLD.CA"),
        period="1mo",
        fetcher=FakeFetcher(),
    )

    assert requested_periods == {"NEW.CA": "max", "OLD.CA": "1mo"}


def _fake_session_factory():
    class Context:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_exc_info):
            return None

    class FakeSession:
        def begin(self):
            return Context()

    class ContextWithSession(Context):
        async def __aenter__(self):
            return FakeSession()

    return lambda: ContextWithSession()


@pytest.mark.asyncio
async def test_daily_pipeline_uses_tv_then_egx_and_skips_eodhd_when_no_gaps(
    monkeypatch,
) -> None:
    today = date(2026, 12, 7)  # Monday
    now_cairo = datetime(2026, 12, 7, 16, 0, tzinfo=ZoneInfo("Africa/Cairo"))
    tickers = ("COMI.CA", "VLMR.CA")
    monkeypatch.setattr(jobs, "EGX30_TICKERS", tickers)

    ingested_sources: list[tuple[str, str, frozenset[str]]] = []
    eodhd_called: list[str] = []
    yahoo_called: list[str] = []
    ranked: list[date] = []
    removed_holidays: list[date] = []

    class FakeTV:
        async def fetch_batch(self, _tickers):
            return {
                "COMI.CA": DailyQuote("COMI.CA", today, 125.0, 127.0, 124.0, 126.5, 1000, "tradingview")
            }

    class FakeEGX:
        async def fetch_batch(self, _tickers, *, fallback_date=None):
            return {
                "VLMR.CA": DailyQuote("VLMR.CA", today, 0.642, 0.644, 0.642, 0.643, 500, "egx_bff")
            }

    class FakeYahoo:
        async def fetch(self, ticker, *, period):
            yahoo_called.append(ticker)
            return FetchedPriceHistory(ticker=ticker, source="yahoo_finance", prices=pd.DataFrame())

    class FakeEodhd:
        async def fetch(self, ticker, *, period):
            eodhd_called.append(ticker)
            return FetchedPriceHistory(ticker=ticker, source="eodhd", prices=pd.DataFrame())

        async def fetch_latest_eod_date(self, ticker):
            raise AssertionError("Should not probe holiday when today has quotes")

    stored_by_ticker = {
        "COMI.CA": [SimpleNamespace(date=date(2026, 12, 6), source="yahoo_finance")],
        "VLMR.CA": [SimpleNamespace(date=date(2026, 12, 6), source="eodhd")],
    }

    async def fake_latest(_session, ticker):
        return stored_by_ticker[ticker][-1]

    async def fake_history(_session, ticker, **_kwargs):
        return list(stored_by_ticker[ticker])

    async def fake_ingest(_session, history, *, preserve_sources=frozenset()):
        ingested_sources.append((history.ticker, history.source, preserve_sources))
        stored_by_ticker[history.ticker].append(
            SimpleNamespace(date=today, source=history.source)
        )
        return IngestionReport(history.ticker, history.source, 1, 0, 0, (today,))

    async def fake_holidays(_session, _start, _end):
        # Mark earlier days in lookback as holidays so only 12-06 & 12-07 are expected
        return {date(2026, 11, 30), date(2026, 12, 1), date(2026, 12, 2), date(2026, 12, 3)}

    async def fake_remove(_session, dates):
        removed_holidays.extend(dates)
        return 0

    async def fake_recalc(_session, _ticker, _d):
        return (today,)

    async def fake_rank(_session, as_of_date, **_kwargs):
        ranked.append(as_of_date)
        return SimpleNamespace(ranked_tickers=tickers, unavailable_tickers=())

    monkeypatch.setattr(jobs, "get_latest_stock_price", fake_latest)
    monkeypatch.setattr(jobs, "get_stock_price_history", fake_history)
    monkeypatch.setattr(jobs, "ingest_price_history", fake_ingest)
    monkeypatch.setattr(jobs, "list_holiday_dates", fake_holidays)
    monkeypatch.setattr(jobs, "remove_auto_detected_holiday", fake_remove)
    monkeypatch.setattr(jobs, "_recalculate_affected_snapshots", fake_recalc)
    monkeypatch.setattr(jobs, "rank_egx30_snapshots", fake_rank)

    results = await jobs.run_daily_market_data_ingestion(
        _fake_session_factory(),
        tickers,
        tradingview_fetcher=FakeTV(),
        egx_client=FakeEGX(),
        yahoo_fetcher=FakeYahoo(),
        eodhd_fetcher=FakeEodhd(),
        now_cairo=now_cairo,
    )

    assert len(results) == 2
    assert ("COMI.CA", "tradingview", frozenset({"yahoo_finance", "eodhd"})) in ingested_sources
    assert ("VLMR.CA", "egx_bff", frozenset({"yahoo_finance", "eodhd"})) in ingested_sources
    # Both tickers reconciled on Yahoo (since today's row is unadjusted), 0 EODHD calls
    assert set(yahoo_called) == {"COMI.CA", "VLMR.CA"}
    assert eodhd_called == []
    assert ranked == [today]
    assert today in removed_holidays


@pytest.mark.asyncio
async def test_daily_pipeline_auto_detects_holiday_only_when_all_three_agree(
    monkeypatch,
) -> None:
    today = date(2026, 12, 7)
    yesterday = date(2026, 12, 6)
    now_cairo = datetime(2026, 12, 7, 16, 0, tzinfo=ZoneInfo("Africa/Cairo"))
    recorded: list[date] = []

    class FakeTV:
        async def fetch_batch(self, _tickers):
            return {
                "COMI.CA": DailyQuote("COMI.CA", yesterday, 125.0, 127.0, 124.0, 125.5, 1000, "tradingview")
            }

    class FakeEGX:
        async def fetch_batch(self, _tickers, *, fallback_date=None):
            return {
                "COMI.CA": DailyQuote("COMI.CA", yesterday, 125.0, 127.0, 124.0, 125.5, 1000, "egx_bff")
            }

    class FakeYahoo:
        async def fetch(self, ticker, *, period):
            return FetchedPriceHistory(ticker=ticker, source="yahoo_finance", prices=pd.DataFrame())

    class FakeEodhd:
        def __init__(self, eod_date: date | None, fail: bool = False) -> None:
            self.eod_date = eod_date
            self.fail = fail

        async def fetch(self, ticker, *, period):
            raise AssertionError("EODHD full fetch should not run on detected holiday")

        async def fetch_latest_eod_date(self, _ticker):
            if self.fail:
                raise RuntimeError("boom")
            return self.eod_date

    async def fake_latest(_session, _ticker):
        return SimpleNamespace(date=yesterday)

    async def fake_history(_session, _ticker, **_kwargs):
        return [SimpleNamespace(date=yesterday, source="yahoo_finance")]

    async def fake_ingest(_session, history, **_kwargs):
        return IngestionReport(history.ticker, history.source, 0, 0, 1, ())

    async def fake_holidays(_session, _start, _end):
        return {date(2026, 11, 30), date(2026, 12, 1), date(2026, 12, 2), date(2026, 12, 3)}

    async def fake_record(_session, d):
        recorded.append(d)
        return True

    monkeypatch.setattr(jobs, "get_latest_stock_price", fake_latest)
    monkeypatch.setattr(jobs, "get_stock_price_history", fake_history)
    monkeypatch.setattr(jobs, "ingest_price_history", fake_ingest)
    monkeypatch.setattr(jobs, "list_holiday_dates", fake_holidays)
    monkeypatch.setattr(jobs, "record_auto_detected_holiday", fake_record)

    # Case 1: EODHD fails -> do NOT record holiday
    await jobs.run_daily_market_data_ingestion(
        _fake_session_factory(),
        ("COMI.CA",),
        tradingview_fetcher=FakeTV(),
        egx_client=FakeEGX(),
        yahoo_fetcher=FakeYahoo(),
        eodhd_fetcher=FakeEodhd(None, fail=True),
        now_cairo=now_cairo,
    )
    assert recorded == []

    # Case 2: All 3 agree yesterday is latest -> record today as auto-detected holiday
    await jobs.run_daily_market_data_ingestion(
        _fake_session_factory(),
        ("COMI.CA",),
        tradingview_fetcher=FakeTV(),
        egx_client=FakeEGX(),
        yahoo_fetcher=FakeYahoo(),
        eodhd_fetcher=FakeEodhd(yesterday, fail=False),
        now_cairo=now_cairo,
    )
    assert recorded == [today]


@pytest.mark.asyncio
async def test_daily_pipeline_fills_remaining_gap_from_eodhd_for_any_ticker(
    monkeypatch,
) -> None:
    today = date(2026, 12, 7)
    now_cairo = datetime(2026, 12, 7, 16, 0, tzinfo=ZoneInfo("Africa/Cairo"))
    eodhd_fetched: list[str] = []

    class FakeTV:
        async def fetch_batch(self, _tickers):
            return {
                "COMI.CA": DailyQuote("COMI.CA", today, 125.0, 127.0, 124.0, 126.5, 1000, "tradingview")
            }

    class FakeEGX:
        async def fetch_batch(self, _tickers, *, fallback_date=None):
            return {}

    class FakeYahoo:
        async def fetch(self, ticker, *, period):
            # Yahoo fails to supply 2026-12-06 gap
            return FetchedPriceHistory(ticker=ticker, source="yahoo_finance", prices=pd.DataFrame())

    class FakeEodhd:
        async def fetch(self, ticker, *, period):
            eodhd_fetched.append(ticker)
            frame = pd.DataFrame(
                [{"Open": 124.0, "High": 126.0, "Low": 123.5, "Close": 125.5, "Adj Close": 125.5, "Volume": 900, "Dividends": 0.0, "Stock Splits": 0.0}],
                index=pd.DatetimeIndex([pd.Timestamp("2026-12-06")], name="date"),
            )
            return FetchedPriceHistory(ticker=ticker, source="eodhd", prices=frame)

    stored = [SimpleNamespace(date=date(2026, 12, 3), source="yahoo_finance")]

    async def fake_latest(_session, _ticker):
        return stored[-1]

    async def fake_history(_session, _ticker, **_kwargs):
        return list(stored)

    async def fake_ingest(_session, history, **_kwargs):
        for d in history.prices.index:
            stored.append(SimpleNamespace(date=d.date(), source=history.source))
        changed = tuple(d.date() for d in history.prices.index)
        return IngestionReport(history.ticker, history.source, len(changed), 0, 0, changed)

    async def fake_holidays(_session, _start, _end):
        return {date(2026, 11, 30), date(2026, 12, 1), date(2026, 12, 2)}

    async def fake_recalc(_session, _ticker, _d):
        return (today,)

    async def fake_remove(_session, _dates):
        return 0

    monkeypatch.setattr(jobs, "get_latest_stock_price", fake_latest)
    monkeypatch.setattr(jobs, "get_stock_price_history", fake_history)
    monkeypatch.setattr(jobs, "ingest_price_history", fake_ingest)
    monkeypatch.setattr(jobs, "list_holiday_dates", fake_holidays)
    monkeypatch.setattr(jobs, "_recalculate_affected_snapshots", fake_recalc)
    monkeypatch.setattr(jobs, "remove_auto_detected_holiday", fake_remove)

    results = await jobs.run_daily_market_data_ingestion(
        _fake_session_factory(),
        ("COMI.CA",),
        tradingview_fetcher=FakeTV(),
        egx_client=FakeEGX(),
        yahoo_fetcher=FakeYahoo(),
        eodhd_fetcher=FakeEodhd(),
        now_cairo=now_cairo,
    )

    assert eodhd_fetched == ["COMI.CA"]
    assert results[0].ingestion is not None
    assert date(2026, 12, 6) in results[0].ingestion.changed_dates
    assert today in results[0].ingestion.changed_dates
