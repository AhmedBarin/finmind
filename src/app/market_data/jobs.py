"""Backfill and recurring market-data ingestion jobs."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import settings
from app.market_data.calendar_repository import (
    list_holiday_dates,
    record_auto_detected_holiday,
    remove_auto_detected_holiday,
)
from app.market_data.config import EGX_TRADING_WEEKDAYS
from app.market_data.daily_providers import (
    DailyQuote,
    EgxBffClient,
    TradingViewDailyFetcher,
    daily_quote_to_history,
)
from app.market_data.fetcher import (
    EodhdFetcher,
    FallbackPriceFetcher,
    PriceFetcher,
    YahooFinanceFetcher,
)
from app.market_data.ingestion import IngestionReport, ingest_price_history
from app.market_data.repository import get_latest_stock_price, get_stock_price_history
from app.technical_analysis.config import EGX30_TICKERS
from app.technical_analysis.liquidity_ranker import rank_egx30_snapshots
from app.technical_analysis.repository import get_snapshot_history
from app.technical_analysis.snapshot_service import calculate_and_persist_snapshot

logger = logging.getLogger(__name__)
CAIRO_TZ = ZoneInfo("Africa/Cairo")
DAILY_SCRAPE_CUTOFF = time(15, 45)
RECENT_GAP_DAYS = 7
_DAILY_ONLY_SOURCES = frozenset({"tradingview", "egx_bff"})
_ADJUSTED_SOURCES = frozenset({"yahoo_finance", "eodhd"})


@dataclass(frozen=True)
class TickerJobResult:
    ticker: str
    ingestion: IngestionReport | None
    error: str | None = None


@dataclass
class _TickerProgress:
    source: str | None = None
    inserted: int = 0
    updated: int = 0
    unchanged: int = 0
    changed_dates: set[date] = field(default_factory=set)
    error: str | None = None

    def merge(self, report: IngestionReport) -> None:
        self.source = report.source
        self.inserted += report.inserted
        self.updated += report.updated
        self.unchanged += report.unchanged
        self.changed_dates.update(report.changed_dates)

    def to_result(self, ticker: str) -> TickerJobResult:
        if self.source is None:
            return TickerJobResult(ticker, None, self.error)
        return TickerJobResult(
            ticker,
            IngestionReport(
                ticker=ticker,
                source=self.source,
                inserted=self.inserted,
                updated=self.updated,
                unchanged=self.unchanged,
                changed_dates=tuple(sorted(self.changed_dates)),
            ),
            self.error,
        )


def _normalize_tickers(tickers: Sequence[str]) -> tuple[str, ...]:
    normalized = tuple(dict.fromkeys(t.strip().upper() for t in tickers))
    if not normalized or any(not ticker for ticker in normalized):
        raise ValueError("tickers must not contain empty values")
    return normalized


async def run_market_data_job(
    session_factory: async_sessionmaker[AsyncSession],
    tickers: Sequence[str],
    *,
    period: str,
    fetcher: PriceFetcher | None = None,
) -> tuple[TickerJobResult, ...]:
    """Fetch and persist each ticker independently.

    Database errors roll back only that ticker. A changed row triggers snapshot
    calculation for existing snapshot dates from the earliest changed date
    onward, plus the newest available price date. Initial full-history loads
    therefore create the current snapshot without quadratic historical work.
    """
    if period not in {"max", "1mo"}:
        raise ValueError("period must be 'max' for backfill or '1mo' for daily runs")

    selected_fetcher = fetcher or FallbackPriceFetcher(
        YahooFinanceFetcher(), EodhdFetcher(), prefer_latest=period == "1mo"
    )
    results: list[TickerJobResult] = []
    normalized_tickers = _normalize_tickers(tickers)
    snapshot_dates_to_rank: set[date] = set()

    for ticker in normalized_tickers:
        try:
            fetch_period = period
            if period == "1mo":
                # Bootstrap a ticker with its full available history through
                # the same daily all-stock job; subsequent runs stay incremental.
                async with session_factory() as session:
                    latest_price = await get_latest_stock_price(session, ticker)
                if latest_price is None:
                    fetch_period = "max"
                    logger.info(
                        "No stored price history for %s; loading provider history.",
                        ticker,
                    )
            history = await selected_fetcher.fetch(ticker, period=fetch_period)
            ticker_key = history.ticker.strip().upper()
            async with session_factory() as session, session.begin():
                report = await ingest_price_history(session, history)
                if report.changed_dates:
                    snapshot_dates_to_rank.update(
                        await _recalculate_affected_snapshots(
                            session,
                            ticker_key,
                            min(report.changed_dates),
                        )
                    )
            results.append(TickerJobResult(ticker_key, report))
            logger.info(
                "Market-data ingestion ticker=%s source=%s inserted=%d updated=%d unchanged=%d",
                ticker_key,
                report.source,
                report.inserted,
                report.updated,
                report.unchanged,
            )
        except Exception as exc:
            logger.exception("Market-data ingestion failed for %s", ticker)
            results.append(TickerJobResult(ticker, None, str(exc)))

    await _rank_universe_snapshots(
        session_factory, normalized_tickers, snapshot_dates_to_rank
    )
    return tuple(results)


async def run_market_data_backfill(
    session_factory: async_sessionmaker[AsyncSession],
    tickers: Sequence[str],
    *,
    fetcher: PriceFetcher | None = None,
) -> tuple[TickerJobResult, ...]:
    """Load maximum available provider history for each ticker."""
    return await run_market_data_job(
        session_factory,
        tickers,
        period="max",
        fetcher=fetcher,
    )


async def run_daily_market_data_ingestion(
    session_factory: async_sessionmaker[AsyncSession],
    tickers: Sequence[str],
    *,
    fetcher: PriceFetcher | None = None,
    tradingview_fetcher: TradingViewDailyFetcher | None = None,
    egx_client: EgxBffClient | None = None,
    yahoo_fetcher: YahooFinanceFetcher | None = None,
    eodhd_fetcher: EodhdFetcher | None = None,
    now_cairo: datetime | None = None,
) -> tuple[TickerJobResult, ...]:
    """Run the daily EGX ingestion pipeline.

    1. Fetch today's close from TradingView in one call, falling back to
       Official EGX BFF for missing tickers.
    2. When on an EGX trading weekday at/after 15:45 Cairo and both TradingView
       and EGX show no new session today, probe one benchmark ticker on EODHD;
       if all three agree there is no session today, record an auto-detected
       holiday in ``egx_market_holidays``.
    3. Check the last 7 days per ticker: fill gaps and reconcile unadjusted
       daily bars via Yahoo Finance first, then use EODHD only for tickers that
       still have missing recent sessions.
    4. Auto-heal any auto-detected holiday if real bars arrive, recalculate
       affected snapshots, and rank EGX30 liquidity.
    """
    if fetcher is not None:
        return await run_market_data_job(
            session_factory,
            tickers,
            period="1mo",
            fetcher=fetcher,
        )

    normalized_tickers = _normalize_tickers(tickers)
    now = now_cairo or datetime.now(CAIRO_TZ)
    if now.tzinfo is None:
        now = now.replace(tzinfo=CAIRO_TZ)
    else:
        now = now.astimezone(CAIRO_TZ)
    today = now.date()

    tv = tradingview_fetcher or TradingViewDailyFetcher()
    egx = egx_client or EgxBffClient()
    yahoo = yahoo_fetcher or YahooFinanceFetcher()
    eodhd = eodhd_fetcher or EodhdFetcher()

    # Stage 1: today's fresh close (TradingView -> EGX BFF fallback)
    tv_ok = False
    tv_quotes: dict[str, DailyQuote] = {}
    try:
        tv_quotes = await tv.fetch_batch(normalized_tickers)
        tv_ok = True
    except Exception as exc:
        logger.warning("TradingView daily fetch failed: %s", exc)

    missing_from_tv = [t for t in normalized_tickers if t not in tv_quotes]
    tv_has_today = any(q.session_date == today for q in tv_quotes.values())
    need_egx_for_holiday = (
        today.weekday() in EGX_TRADING_WEEKDAYS
        and now.time() >= DAILY_SCRAPE_CUTOFF
        and tv_ok
        and not tv_has_today
    )

    egx_ok = False
    egx_quotes: dict[str, DailyQuote] = {}
    if missing_from_tv or need_egx_for_holiday:
        try:
            egx_quotes = await egx.fetch_batch(
                normalized_tickers, fallback_date=today
            )
            egx_ok = True
        except Exception as exc:
            logger.warning("EGX BFF market-watch fetch failed: %s", exc)

    # Tri-source holiday detection: TradingView + EGX BFF + 1 EODHD probe
    holiday_detected = False
    if need_egx_for_holiday and egx_ok:
        async with session_factory() as session:
            egx_no_new_session = await _egx_has_no_new_session(
                session, egx_quotes, today
            )
        if egx_no_new_session:
            benchmark = (
                "COMI.CA" if "COMI.CA" in normalized_tickers else normalized_tickers[0]
            )
            try:
                eod_date = await eodhd.fetch_latest_eod_date(benchmark)
            except Exception as exc:
                logger.warning("EODHD holiday probe failed for %s: %s", benchmark, exc)
                eod_date = None
            if eod_date is not None and eod_date < today:
                async with session_factory() as session, session.begin():
                    inserted_hol = await record_auto_detected_holiday(session, today)
                holiday_detected = True
                logger.info(
                    "Auto-detected EGX non-trading day date=%s inserted=%s "
                    "(tv/egx/eodhd=%s)",
                    today,
                    inserted_hol,
                    eod_date,
                )

    fresh_quotes: dict[str, DailyQuote] = {}
    for ticker in normalized_tickers:
        quote = tv_quotes.get(ticker) or egx_quotes.get(ticker)
        if quote is None:
            continue
        if (
            holiday_detected
            and quote.source == "egx_bff"
            and quote.session_date == today
        ):
            continue
        fresh_quotes[ticker] = quote

    progress = {ticker: _TickerProgress() for ticker in normalized_tickers}
    for ticker, quote in fresh_quotes.items():
        try:
            async with session_factory() as session, session.begin():
                report = await ingest_price_history(
                    session,
                    daily_quote_to_history(quote),
                    preserve_sources=_ADJUSTED_SOURCES,
                )
            progress[ticker].merge(report)
        except Exception as exc:
            logger.exception("Daily quote ingestion failed for %s", ticker)
            progress[ticker].error = str(exc)

    # Stage 2 & 3: last 7 days missing-session & adjustment reconciliation
    lookback_start = today - timedelta(days=RECENT_GAP_DAYS)
    async with session_factory() as session:
        holidays = await list_holiday_dates(session, lookback_start, today)

    if today in holidays or holiday_detected:
        latest_expected = today - timedelta(days=1)
    elif any(q.session_date == today for q in fresh_quotes.values()):
        latest_expected = today
    elif (
        today.weekday() in EGX_TRADING_WEEKDAYS
        and now.time() >= DAILY_SCRAPE_CUTOFF
    ):
        latest_expected = today
    else:
        latest_expected = today - timedelta(days=1)

    expected_recent = _expected_sessions_in_window(
        lookback_start, latest_expected, holidays
    )

    fallback_fetcher = FallbackPriceFetcher(yahoo, eodhd)
    snapshot_dates_to_rank: set[date] = set()

    for ticker in normalized_tickers:
        state = progress[ticker]
        try:
            async with session_factory() as session:
                latest_price = await get_latest_stock_price(session, ticker)

            if latest_price is None:
                logger.info(
                    "No stored price history for %s; loading full history.", ticker
                )
                history = await fallback_fetcher.fetch(ticker, period="max")
                ticker_key = history.ticker.strip().upper()
                async with session_factory() as session, session.begin():
                    report = await ingest_price_history(session, history)
                state.merge(report)
                ticker = ticker_key
            else:
                async with session_factory() as session:
                    recent_rows = await get_stock_price_history(
                        session,
                        ticker,
                        start_date=lookback_start,
                        end_date=today,
                    )
                stored_dates = {row.date for row in recent_rows}
                missing_recent = expected_recent - stored_dates
                needs_reconcile = any(
                    row.source in _DAILY_ONLY_SOURCES for row in recent_rows
                )

                if missing_recent or needs_reconcile:
                    try:
                        yahoo_history = await yahoo.fetch(ticker, period="1mo")
                        if not yahoo_history.prices.empty:
                            async with session_factory() as session, session.begin():
                                report = await ingest_price_history(
                                    session, yahoo_history
                                )
                            state.merge(report)
                    except Exception as exc:
                        logger.warning(
                            "Yahoo reconciliation failed for %s: %s", ticker, exc
                        )

                if missing_recent:
                    async with session_factory() as session:
                        refreshed_rows = await get_stock_price_history(
                            session,
                            ticker,
                            start_date=lookback_start,
                            end_date=today,
                        )
                    still_missing = expected_recent - {
                        row.date for row in refreshed_rows
                    }
                    if still_missing:
                        try:
                            eodhd_history = await eodhd.fetch(ticker, period="1mo")
                            if not eodhd_history.prices.empty:
                                async with session_factory() as session, session.begin():
                                    report = await ingest_price_history(
                                        session,
                                        eodhd_history,
                                        preserve_sources=frozenset({"yahoo_finance"}),
                                    )
                                state.merge(report)
                        except Exception as exc:
                            logger.warning(
                                "EODHD gap fallback failed for %s: %s", ticker, exc
                            )
                            if state.source is None:
                                state.error = str(exc)

            if state.changed_dates:
                async with session_factory() as session, session.begin():
                    await remove_auto_detected_holiday(session, state.changed_dates)
                    snapshot_dates_to_rank.update(
                        await _recalculate_affected_snapshots(
                            session,
                            ticker,
                            min(state.changed_dates),
                        )
                    )
        except Exception as exc:
            logger.exception("Daily reconciliation failed for %s", ticker)
            if state.error is None:
                state.error = str(exc)

    await _rank_universe_snapshots(
        session_factory, normalized_tickers, snapshot_dates_to_rank
    )
    return tuple(progress[ticker].to_result(ticker) for ticker in normalized_tickers)


def _expected_sessions_in_window(
    start_date: date,
    end_date: date,
    holidays: set[date],
) -> set[date]:
    if end_date < start_date:
        return set()
    days = (end_date - start_date).days + 1
    return {
        candidate
        for offset in range(days)
        if (candidate := start_date + timedelta(days=offset)).weekday()
        in EGX_TRADING_WEEKDAYS
        and candidate not in holidays
    }


async def _egx_has_no_new_session(
    session: AsyncSession,
    egx_quotes: dict[str, DailyQuote],
    today: date,
) -> bool:
    """Return True when EGX BFF either predates ``today`` or repeats prior bars."""
    today_quotes = [q for q in egx_quotes.values() if q.session_date == today]
    if not today_quotes:
        return True
    compared = 0
    for quote in today_quotes:
        latest = await get_latest_stock_price(session, quote.ticker)
        if latest is None or latest.date >= today:
            continue
        compared += 1
        same_bar = (
            latest.raw_open is not None
            and abs(float(latest.raw_open) - quote.open) <= 1e-4
            and latest.raw_high is not None
            and abs(float(latest.raw_high) - quote.high) <= 1e-4
            and latest.raw_low is not None
            and abs(float(latest.raw_low) - quote.low) <= 1e-4
            and latest.raw_close is not None
            and abs(float(latest.raw_close) - quote.close) <= 1e-4
            and (latest.volume or 0) == quote.volume
        )
        if not same_bar:
            return False
    return compared > 0


async def _rank_universe_snapshots(
    session_factory: async_sessionmaker[AsyncSession],
    normalized_tickers: tuple[str, ...],
    snapshot_dates_to_rank: set[date],
) -> None:
    if set(EGX30_TICKERS).issubset(normalized_tickers) and snapshot_dates_to_rank:
        for as_of_date in sorted(snapshot_dates_to_rank):
            try:
                async with session_factory() as session, session.begin():
                    rank_report = await rank_egx30_snapshots(
                        session,
                        as_of_date,
                        include_non_valid=settings.allow_non_valid_recommendation_data,
                    )
                logger.info(
                    "EGX30 liquidity ranks date=%s ranked=%d unavailable=%d",
                    as_of_date,
                    len(rank_report.ranked_tickers),
                    len(rank_report.unavailable_tickers),
                )
            except Exception:
                logger.exception("EGX30 liquidity ranking failed for %s", as_of_date)


async def _recalculate_affected_snapshots(
    session: AsyncSession,
    ticker: str,
    earliest_changed_date: date,
) -> tuple[date, ...]:
    latest_price = await get_latest_stock_price(session, ticker)
    if latest_price is None:
        return ()

    existing_snapshots = await get_snapshot_history(
        session,
        ticker,
        start_date=earliest_changed_date,
        end_date=latest_price.date,
    )
    snapshot_dates = {snapshot.date for snapshot in existing_snapshots}
    snapshot_dates.add(latest_price.date)

    for snapshot_date in sorted(snapshot_dates):
        await calculate_and_persist_snapshot(
            session,
            ticker,
            snapshot_date,
        )
    return tuple(sorted(snapshot_dates))
