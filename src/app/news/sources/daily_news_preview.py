"""Preview-only Daily News Egypt adapter.

This module deliberately does not register the source, persist articles, or
start scheduling. It is the verification step before full ingestion wiring.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
from datetime import UTC, datetime, timedelta, timezone
from urllib.parse import quote_plus, urlparse

import httpx
from bs4 import BeautifulSoup

from app.companies.catalog import EGX_COMPANIES
from app.news.schemas import FetchedArticle
from app.news.sources.base import NewsSourceAdapter

SOURCE_KEY = "daily_news_egypt"
BASE_URL = "https://www.dailynewsegypt.com"
CAIRO = timezone(timedelta(hours=2))
MAX_AGE_DAYS = int(os.getenv("DAILY_NEWS_MAX_AGE_DAYS", "30"))
PER_TICKER = int(os.getenv("DAILY_NEWS_PREVIEW_PER_TICKER", "3"))
TICKERS = tuple(
    ticker.strip().upper()
    for ticker in os.getenv("DAILY_NEWS_PREVIEW_TICKERS", "COMI,SWDY,ETEL,TMGH").split(
        ","
    )
    if ticker.strip()
)


# Matches the same pattern as the migration that cleaned older titles.
SITE_SUFFIX = re.compile(r"\s+[-–|]\s*daily\s*news\s*egypt\s*$", re.IGNORECASE)


class DailyNewsPreviewSource(NewsSourceAdapter):
    source_key = SOURCE_KEY
    name = "Daily News Egypt"
    base_url = BASE_URL
    source_type = "news_provider"
    content_policy = "full_text"

    def __init__(
        self,
        *,
        timeout_seconds: float = 25,
        tickers: tuple[str, ...] | None = None,
        per_ticker: int | None = None,
    ) -> None:
        self.timeout_seconds = timeout_seconds
        self.tickers = tickers or TICKERS
        self.per_ticker = per_ticker or PER_TICKER

    @staticmethod
    def clean_text(value: str | None) -> str:
        return re.sub(r"\s+", " ", value or "").strip()

    @classmethod
    def strip_site_name(cls, title: str) -> str:
        """The page title ends with " - Dailynewsegypt"; the feed shows the source separately."""
        return SITE_SUFFIX.sub("", title)

    @classmethod
    def detect_language(cls, text: str) -> str:
        arabic = len(re.findall(r"[\u0600-\u06FF]", text))
        latin = len(re.findall(r"[A-Za-z]", text))
        if arabic and latin and min(arabic, latin) / max(arabic, latin) > 0.2:
            return "mixed"
        return "ar" if arabic > latin else "en"

    @classmethod
    def parse_date(cls, value: str | None) -> datetime | None:
        if not value:
            return None
        value = value.strip()
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=CAIRO)

    @classmethod
    def extract_url_date(cls, url: str) -> datetime | None:
        """Extract the publication date encoded in Daily News URLs.

        Daily News Egypt article URLs commonly contain ``/YYYY/MM/DD/``.
        This is used only as a fallback when page metadata and the WordPress
        API do not provide a usable publication timestamp.
        """
        match = re.search(
            r"/(20\d{2})/(0[1-9]|1[0-2])/(0[1-9]|[12]\d|3[01])(?:/|$)", url
        )
        if not match:
            return None
        try:
            return datetime(
                int(match.group(1)),
                int(match.group(2)),
                int(match.group(3)),
                tzinfo=CAIRO,
            )
        except ValueError:
            return None

    @classmethod
    def clearly_before(
        cls, api_date: str | None, url: str, cutoff: datetime
    ) -> bool:
        """True when the search date (or URL date) is a full day before ``cutoff``.

        The page can still move the date within the same day, so keep a day of
        slack and only skip results that are certainly too old.
        """
        known = cls.parse_date(api_date) or cls.extract_url_date(url)
        return known is not None and known < cutoff - timedelta(days=1)

    @classmethod
    def resolve_published_at(
        cls,
        *,
        article: FetchedArticle,
        api_date: str | None,
        url: str,
        now: datetime | None = None,
    ) -> tuple[datetime | None, str | None]:
        """Resolve publication time without substituting retrieval time.

        The source page is authoritative when it exposes a valid date. The
        WordPress API and URL date are deterministic fallbacks. Unknown dates
        remain unknown so date filters cannot silently include an article at
        the time it was scraped.
        """
        url_date = cls.extract_url_date(url)
        page_date = article.published_at
        api_published_at = cls.parse_date(api_date)

        # Daily News frequently exposes a generic/current value in a loose
        # ``date`` meta tag. When the URL contains the article's canonical
        # YYYY/MM/DD date, prefer it whenever the page metadata disagrees.
        # Preserve the page timestamp only when it agrees with that date.
        if url_date is not None:
            if page_date is not None and page_date.date() == url_date.date():
                published_at = page_date
                source = "page_metadata"
            else:
                published_at = url_date
                source = "url"
        elif page_date is not None:
            published_at = page_date
            source = "page_metadata"
        else:
            published_at = api_published_at
            source = "wordpress_api" if published_at else None

        if published_at is None:
            return None, None

        if published_at.tzinfo is None:
            published_at = published_at.replace(tzinfo=CAIRO)
        published_at = published_at.astimezone(UTC)
        reference = now or datetime.now(UTC)
        if reference.tzinfo is None:
            reference = reference.replace(tzinfo=UTC)
        if published_at > reference + timedelta(days=1):
            return None, "future_date"
        return published_at, source

    @classmethod
    def extract_date(cls, soup: BeautifulSoup) -> datetime | None:
        candidates: list[str] = []
        for tag in soup.find_all("time"):
            candidates.extend([tag.get("datetime", ""), tag.get_text(" ", strip=True)])
        for tag in soup.find_all("meta"):
            key = (
                tag.get("property") or tag.get("name") or tag.get("itemprop") or ""
            ).lower()
            if key in {"article:published_time", "datepublished", "date", "pubdate"}:
                candidates.append(tag.get("content", ""))
        for script in soup.find_all("script", type="application/ld+json"):
            try:
                value = json.loads(script.string or script.get_text())
            except (json.JSONDecodeError, TypeError):
                continue
            objects = value if isinstance(value, list) else [value]
            for item in objects:
                if isinstance(item, dict):
                    candidates.extend(
                        [item.get("datePublished", ""), item.get("dateCreated", "")]
                    )
        for candidate in candidates:
            parsed = cls.parse_date(candidate)
            if parsed:
                return parsed
        return None

    # The post's own text. The wider <article> and <main> also hold the
    # breadcrumb, share buttons, tags and a "You Might Also Like" list whose
    # headlines named other companies and got linked to them.
    BODY_SELECTORS = (
        "[class*='entry-content']",
        "[class*='article-content']",
        "[class*='article-body']",
    )
    FALLBACK_SELECTORS = ("article", "main")
    NOISE_SELECTORS = (
        "script",
        "style",
        "[class*='related']",
        "[class*='share-action']",
        "[class*='sharedaddy']",
        "[class*='jp-relatedposts']",
    )
    _BOILERPLATE_MARKERS = (
        re.compile(r"\bTo follow Daily News Egypt on WhatsApp\b", re.IGNORECASE),
        re.compile(r"\bTo follow Daily News Egypt on Telegram\b", re.IGNORECASE),
        re.compile(r"\bTAGGED:", re.IGNORECASE),
        re.compile(r"\bShare This Article\b", re.IGNORECASE),
        re.compile(r"\bYou Might Also Like\b", re.IGNORECASE),
    )

    @classmethod
    def strip_boilerplate(cls, text: str) -> str:
        """Remove trailing Daily News promos, tags, share widgets, and related links."""
        cutoff = len(text)
        for pattern in cls._BOILERPLATE_MARKERS:
            match = pattern.search(text)
            if match is not None and match.start() < cutoff:
                cutoff = match.start()
        return text[:cutoff].strip()

    @classmethod
    def extract_body(cls, soup: BeautifulSoup) -> str:
        for element in soup.select(", ".join(cls.NOISE_SELECTORS)):
            element.decompose()
        for selectors in (cls.BODY_SELECTORS, cls.FALLBACK_SELECTORS):
            candidates = [
                text
                for selector in selectors
                for element in soup.select(selector)
                if len(
                    text := cls.strip_boilerplate(
                        cls.clean_text(element.get_text(" ", strip=True))
                    )
                )
                >= 120
            ]
            if candidates:
                return max(candidates, key=len)
        return ""

    @classmethod
    def extract_article(cls, html: str, url: str) -> FetchedArticle | None:
        soup = BeautifulSoup(html, "html.parser")
        title_tag = soup.find("meta", property="og:title")
        title = cls.clean_text(title_tag.get("content") if title_tag else "")
        if not title:
            heading = soup.find("h1") or soup.find("title")
            title = cls.clean_text(heading.get_text(" ", strip=True) if heading else "")
        title = cls.strip_site_name(title)
        if not title:
            return None

        body = cls.extract_body(soup)
        published_at = cls.extract_date(soup)
        raw_metadata = {
            "source_adapter": cls.source_key,
            "host": urlparse(url).netloc,
        }
        return FetchedArticle(
            source_url=url,
            canonical_url=url,
            title_original=title,
            body_original=body or None,
            language=cls.detect_language(f"{title} {body}"),
            published_at=published_at,
            raw_metadata=raw_metadata,
        )

    @staticmethod
    def matches_ticker(article: FetchedArticle, ticker: str) -> bool:
        alias = EGX_COMPANIES[ticker]
        title = article.title_original
        body = article.body_original or ""
        pattern = rf"(?<![A-Za-z]){re.escape(alias)}(?![A-Za-z])"
        # Match uppercase ticker symbols case-sensitively so tickers like EAST
        # do not match ordinary prose such as "Middle East".
        ticker_pattern = rf"(?<![A-Za-z]){re.escape(ticker)}(?![A-Za-z])"
        if re.search(pattern, title, re.IGNORECASE) or re.search(ticker_pattern, title):
            return True
        body_hits = len(re.findall(pattern, body, re.IGNORECASE))
        body_hits += len(re.findall(ticker_pattern, body))
        return body_hits >= 2

    async def _search(
        self, client: httpx.AsyncClient, query: str
    ) -> list[tuple[str, str | None]]:
        endpoint = (
            f"{BASE_URL}/wp-json/wp/v2/posts?search={quote_plus(query)}"
            "&per_page=20&orderby=date&order=desc&_fields=link,date,title"
        )
        response = await client.get(endpoint)
        response.raise_for_status()
        rows = response.json()
        return [
            (row.get("link", ""), row.get("date")) for row in rows if row.get("link")
        ]

    async def fetch_articles(
        self, *, since: datetime | None = None
    ) -> list[FetchedArticle]:
        cutoff = since or (datetime.now(UTC) - timedelta(days=MAX_AGE_DAYS))
        if cutoff.tzinfo is None:
            raise ValueError("since must be timezone-aware")
        headers = {
            "User-Agent": "FinMindNewsResearchBot/1.0",
            "Accept-Language": "ar,en;q=0.8",
        }
        results: list[FetchedArticle] = []
        seen: set[str] = set()
        async with httpx.AsyncClient(
            headers=headers, timeout=self.timeout_seconds, follow_redirects=True
        ) as client:
            for ticker in self.tickers:
                print(
                    f"Searching Daily News Egypt for {ticker} ({EGX_COMPANIES[ticker]})..."
                )
                candidates: dict[str, str | None] = {}
                for query in (ticker, EGX_COMPANIES[ticker]):
                    try:
                        for url, api_date in await self._search(client, query):
                            candidates.setdefault(url, api_date)
                    except (httpx.HTTPError, ValueError) as exc:
                        print(f"Search failed for {ticker}: {exc}")
                        break
                for url, api_date in candidates.items():
                    if url in seen or self.clearly_before(api_date, url, cutoff):
                        # Search results carry a date; skip old ones before
                        # downloading the page (most of the ~40 per ticker).
                        continue
                    try:
                        response = await client.get(url)
                        response.raise_for_status()
                        article = self.extract_article(response.text, url)
                    except (httpx.HTTPError, ValueError) as exc:
                        print(f"Article failed: {url} ({exc})")
                        continue
                    if article is None or not self.matches_ticker(article, ticker):
                        continue
                    published_at, date_source = self.resolve_published_at(
                        article=article,
                        api_date=api_date,
                        url=url,
                    )
                    if published_at is None:
                        print(
                            f"Skipping article without a reliable publication date: {url}"
                        )
                        continue
                    article = article.model_copy(
                        update={
                            "published_at": published_at,
                            "raw_metadata": {
                                **article.raw_metadata,
                                "published_at_source": date_source,
                            },
                        }
                    )
                    if article.published_at < cutoff:
                        continue
                    article.raw_metadata["daily_news_listing_tickers"] = [ticker]
                    article.raw_metadata["discovered_via"] = (
                        "daily_news_wordpress_search"
                    )
                    seen.add(url)
                    results.append(article)
                    print(f"  {published_at:%Y-%m-%d} {article.title_original[:90]}")
                    if (
                        sum(
                            1
                            for item in results
                            if ticker
                            in item.raw_metadata.get("daily_news_listing_tickers", [])
                        )
                        >= self.per_ticker
                    ):
                        break
        print(f"Daily News Egypt preview complete: {len(results)} articles")
        return results


async def main() -> None:
    source = DailyNewsPreviewSource()
    await source.fetch_articles()


if __name__ == "__main__":
    asyncio.run(main())
