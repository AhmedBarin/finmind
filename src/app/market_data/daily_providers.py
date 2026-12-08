"""Fast daily close and market-status providers for EGX30 (TradingView & EGX BFF)."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pandas as pd

from app.core.tickers import normalize_egx_ticker
from app.market_data.fetcher import FetchedPriceHistory

CAIRO_TZ = ZoneInfo("Africa/Cairo")


@dataclass(frozen=True)
class DailyQuote:
    """One ticker's latest daily OHLCV bar from a fast daily feed."""

    ticker: str
    session_date: date
    open: float
    high: float
    low: float
    close: float
    volume: int
    source: str


@dataclass(frozen=True)
class MarketStatusSnapshot:
    """Live EGX trading session state returned by Official EGX BFF."""

    status: str
    status_ar: str | None
    status_date: datetime | None
    is_open: bool
    source: str = "egx_bff"


def _positive_float(value: object) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) and parsed > 0 else None


def _non_negative_int(value: object) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(parsed) or parsed < 0:
        return None
    return int(round(parsed))


def _canonical_market_ticker(ticker: str) -> str:
    return normalize_egx_ticker(ticker)


class TradingViewDailyFetcher:
    """Fetch the latest daily OHLCV bar for EGX tickers in one HTTP call."""

    source = "tradingview"
    URL = "https://scanner.tradingview.com/egypt/scan"

    def __init__(
        self,
        *,
        client: httpx.AsyncClient | None = None,
        timeout_seconds: float = 20.0,
    ) -> None:
        self._client = client
        self._timeout_seconds = timeout_seconds

    async def fetch_batch(self, tickers: Sequence[str]) -> dict[str, DailyQuote]:
        canonical = [_canonical_market_ticker(t) for t in tickers if t.strip()]
        if not canonical:
            return {}
        base_codes = list(dict.fromkeys(t.removesuffix(".CA") for t in canonical))
        payload = {
            "symbols": {
                "tickers": [f"EGX:{code}" for code in base_codes],
                "query": {"types": []},
            },
            "columns": ["name", "open", "high", "low", "close", "volume", "time"],
        }
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
            "Content-Type": "application/json",
        }
        if self._client is None:
            async with httpx.AsyncClient(timeout=self._timeout_seconds) as client:
                response = await client.post(self.URL, headers=headers, json=payload)
        else:
            response = await self._client.post(self.URL, headers=headers, json=payload)
        response.raise_for_status()
        body = response.json()
        if not isinstance(body, dict):
            raise RuntimeError("TradingView returned an unexpected payload")

        requested_set = set(canonical)
        quotes: dict[str, DailyQuote] = {}
        for item in body.get("data") or []:
            if not isinstance(item, dict):
                continue
            vals = item.get("d")
            if not isinstance(vals, list) or len(vals) < 7:
                continue
            name, open_p, high_p, low_p, close_p, volume_val, time_val = vals[:7]
            symbol = str(item.get("s") or "")
            raw_code = str(name or symbol.split(":")[-1]).strip().upper()
            if not raw_code:
                continue
            ticker_key = _canonical_market_ticker(raw_code)
            if ticker_key not in requested_set:
                continue

            session_date = _parse_unix_cairo_date(time_val)
            o = _positive_float(open_p)
            h = _positive_float(high_p)
            l = _positive_float(low_p)
            c = _positive_float(close_p)
            v = _non_negative_int(volume_val)
            if None in (session_date, o, h, l, c, v):
                continue
            assert session_date is not None and o is not None and h is not None and l is not None and c is not None and v is not None
            quotes[ticker_key] = DailyQuote(
                ticker=ticker_key,
                session_date=session_date,
                open=o,
                high=h,
                low=l,
                close=c,
                volume=v,
                source=self.source,
            )
        return quotes


class EgxBffClient:
    """Official EGX Beta BFF client for market watch bars and live market status."""

    source = "egx_bff"
    BASE_URL = "https://beta.egx.com.eg/api/bff/egx"
    DEFAULT_HEADERS = {
        "Accept": "application/json",
        "x-egx-bff-request": "1",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
    }

    def __init__(
        self,
        *,
        client: httpx.AsyncClient | None = None,
        timeout_seconds: float = 20.0,
    ) -> None:
        self._client = client
        self._timeout_seconds = timeout_seconds

    async def _get_json(self, path: str, *, params: dict[str, Any] | None = None) -> dict[str, Any]:
        url = f"{self.BASE_URL}{path}"
        if self._client is None:
            async with httpx.AsyncClient(
                headers=self.DEFAULT_HEADERS,
                timeout=self._timeout_seconds,
                follow_redirects=True,
            ) as client:
                response = await client.get(url, params=params)
        else:
            response = await self._client.get(
                url, headers=self.DEFAULT_HEADERS, params=params
            )
        response.raise_for_status()
        body = response.json()
        if not isinstance(body, dict):
            raise RuntimeError(f"EGX BFF {path} returned unexpected payload")
        return body

    async def fetch_market_status(self) -> MarketStatusSnapshot:
        """Fetch live EGX session state (Open / Closed)."""
        body = await self._get_json("/market-status")
        data = body.get("data")
        if not isinstance(data, dict) or not data.get("status"):
            raise RuntimeError("EGX BFF market-status missing data.status")
        status_text = str(data["status"]).strip()
        status_ar_raw = data.get("status_Ar")
        status_ar = str(status_ar_raw).strip() if status_ar_raw else None
        status_date = _parse_egx_datetime(data.get("statusDate"))
        return MarketStatusSnapshot(
            status=status_text,
            status_ar=status_ar,
            status_date=status_date,
            is_open=status_text.casefold() == "open",
            source=self.source,
        )

    async def fetch_index_series(
        self,
        index_name: str = "CASE30",
        *,
        interval: int = 400,
    ) -> list[tuple[date, float]]:
        """Fetch chronological daily closes for an official EGX index."""
        body = await self._get_json(
            "/index-data",
            params={"interval": interval, "indexName": index_name},
        )
        data = body.get("data")
        if not isinstance(data, dict):
            raise RuntimeError(f"EGX BFF index-data missing data object for {index_name}")

        by_date: dict[date, float] = {}
        interval_rows = data.get("intervalIndex")
        if isinstance(interval_rows, list):
            for item in interval_rows:
                if not isinstance(item, dict):
                    continue
                day = _parse_iso_date_prefix(item.get("indexDay"))
                close = _positive_float(item.get("indexClose")) or _positive_float(
                    item.get("indexValue")
                )
                if day is not None and close is not None:
                    by_date[day] = round(close, 2)

        live = data.get("liveIndex")
        if isinstance(live, dict):
            live_day = _parse_iso_date_prefix(live.get("indexDay"))
            live_close = _positive_float(live.get("indexClose")) or _positive_float(
                live.get("indexValue")
            )
            if live_day is not None and live_close is not None:
                by_date[live_day] = round(live_close, 2)

        return sorted(by_date.items())

    async def fetch_batch(
        self,
        tickers: Sequence[str],
        *,
        fallback_date: date | None = None,
    ) -> dict[str, DailyQuote]:
        """Fetch daily bars from EGX market-watch, keyed by ``TICKER.CA``."""
        canonical = [_canonical_market_ticker(t) for t in tickers if t.strip()]
        if not canonical:
            return {}
        requested_set = set(canonical)

        body = await self._get_json("/market-watch", params={"Page": 1, "PageSize": 300})
        outer_data = body.get("data")
        items = outer_data.get("data") if isinstance(outer_data, dict) else outer_data
        if not isinstance(items, list):
            raise RuntimeError("EGX BFF market-watch returned unexpected data shape")

        quotes: dict[str, DailyQuote] = {}
        for item in items:
            if not isinstance(item, dict):
                continue
            reuters = item.get("reuters")
            if not isinstance(reuters, str) or not reuters.strip():
                continue
            try:
                ticker_key = _canonical_market_ticker(reuters)
            except ValueError:
                continue
            if ticker_key not in requested_set:
                continue

            session_date = (
                _parse_egx_writetime(item.get("writeTime"))
                or _parse_iso_date_prefix(item.get("lastTradeDate"))
                or fallback_date
            )
            o = _positive_float(item.get("openPrice"))
            h = _positive_float(item.get("high"))
            l = _positive_float(item.get("low"))
            c = _positive_float(item.get("closePrice")) or _positive_float(item.get("lastPrice"))
            v = _non_negative_int(item.get("volume"))
            if None in (session_date, o, h, l, c, v):
                continue
            assert session_date is not None and o is not None and h is not None and l is not None and c is not None and v is not None
            quotes[ticker_key] = DailyQuote(
                ticker=ticker_key,
                session_date=session_date,
                open=o,
                high=h,
                low=l,
                close=c,
                volume=v,
                source=self.source,
            )
        return quotes


def daily_quote_to_history(quote: DailyQuote) -> FetchedPriceHistory:
    """Convert one ``DailyQuote`` into the 1-row ``FetchedPriceHistory`` ingestion contract."""
    frame = pd.DataFrame(
        [
            {
                "Open": quote.open,
                "High": quote.high,
                "Low": quote.low,
                "Close": quote.close,
                "Adj Close": quote.close,
                "Volume": quote.volume,
                "Dividends": 0.0,
                "Stock Splits": 0.0,
            }
        ],
        index=pd.DatetimeIndex([pd.Timestamp(quote.session_date)], name="date"),
    )
    return FetchedPriceHistory(ticker=quote.ticker, source=quote.source, prices=frame)


def _parse_unix_cairo_date(value: object) -> date | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        ts = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(ts):
        return None
    return datetime.fromtimestamp(ts, tz=CAIRO_TZ).date()


def _parse_egx_writetime(value: object) -> date | None:
    if value is None:
        return None
    text = str(value).strip()
    if len(text) >= 8 and text[:8].isdigit():
        try:
            return datetime.strptime(text[:8], "%Y%m%d").date()
        except ValueError:
            return None
    return None


def _parse_iso_date_prefix(value: object) -> date | None:
    if not isinstance(value, str) or len(value.strip()) < 10:
        return None
    try:
        return date.fromisoformat(value.strip()[:10])
    except ValueError:
        return None


def _parse_egx_datetime(value: object) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=CAIRO_TZ)
