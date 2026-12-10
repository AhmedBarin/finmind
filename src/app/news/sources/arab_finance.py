"""Arab Finance RSS source, enriched from each article's public page.

The feeds supply links and publication dates. Only recent articles are opened,
over plain HTTP, to read the title and excerpt from the page's meta tags; only
an excerpt is persisted by the source policy, never full page markup.
"""

from __future__ import annotations

import asyncio
import os
import re
import xml.etree.ElementTree as ET
from collections.abc import AsyncIterator
from datetime import datetime
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup

from app.news.schemas import FetchedArticle
from app.news.sources.base import NewsSourceAdapter
from app.news.sources.http import PageFetcher, SourceFetchError


RSS_INDEX_URL = "https://admin.arabfinance.com/ar/RSS/RSSList"
BASE_URL = "https://www.arabfinance.com"
CAIRO_TZ = ZoneInfo("Africa/Cairo")
USER_AGENT = "FinMind-ArabFinance/1.0 (+read-only RSS source)"
ARABIC_MONTHS = {
    "يناير": 1, "فبراير": 2, "مارس": 3, "أبريل": 4, "ابريل": 4,
    "مايو": 5, "يونيو": 6, "يوليو": 7, "أغسطس": 8, "اغسطس": 8,
    "سبتمبر": 9, "أكتوبر": 10, "اكتوبر": 10, "نوفمبر": 11, "ديسمبر": 12,
}
BATCH_SIZE = 10
ARTICLE_ID_RE = re.compile(r"/news/(?:newdetails/)?(\d+)", re.IGNORECASE)


def _clean(value: str | None) -> str:
    return " ".join((value or "").split())


def _parse_date(value: str | None) -> datetime | None:
    value = _clean(value)
    if not value:
        return None
    try:
        parsed = parsedate_to_datetime(value)
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=CAIRO_TZ)
    except (TypeError, ValueError, OverflowError):
        pass
    match = re.search(r"(\d{1,2})\s+([\u0600-\u06ff]+)\s+(20\d{2})", value)
    if match and match.group(2) in ARABIC_MONTHS:
        return datetime(
            int(match.group(3)), ARABIC_MONTHS[match.group(2)], int(match.group(1)),
            tzinfo=CAIRO_TZ,
        )
    for fmt in (
        "%Y-%m-%dT%H:%M:%S%z",
        "%Y-%m-%d",
        "%d/%m/%Y",
        "%d %B %Y",
        "%d %b %Y",
    ):
        try:
            parsed = datetime.strptime(value, fmt)
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=CAIRO_TZ)
        except ValueError:
            continue
    return None


def _feed_urls(html: str, page_url: str) -> list[str]:
    soup = BeautifulSoup(html, "html.parser")
    result: list[str] = []
    for anchor in soup.find_all("a", href=True):
        href = str(anchor["href"]).strip()
        label = anchor.get_text(" ", strip=True).lower()
        if not href or href.startswith(("#", "javascript:")):
            continue
        if "rss" not in href.lower() and "xml" not in href.lower() and "feed" not in label:
            continue
        url = urljoin(page_url, href)
        if url.rstrip("/") != page_url.rstrip("/") and url not in result:
            result.append(url)
    return result


def _feed_items(body: bytes) -> list[dict[str, str]]:
    root = ET.fromstring(body)
    items: list[dict[str, str]] = []
    for item in root.iter():
        if item.tag.rsplit("}", 1)[-1] not in {"item", "entry"}:
            continue
        values: dict[str, str] = {}
        for child in item:
            key = child.tag.rsplit("}", 1)[-1].lower()
            if key == "link":
                values[key] = child.attrib.get("href", "") or _clean(child.text)
            elif key in {"title", "description", "summary", "pubdate", "published", "updated", "date"}:
                values[key] = _clean(child.text)
        if values.get("link"):
            values["summary"] = values.get("description") or values.get("summary", "")
            items.append(values)
    return items


def _feed_date(item: dict[str, str]) -> datetime | None:
    # Arab Finance dates its items with <a10:updated>, not <pubDate>.
    return _parse_date(
        item.get("pubdate") or item.get("published") or item.get("updated")
    )


class ArabFinanceSource(NewsSourceAdapter):
    source_key = "arab_finance"
    name = "Arab Finance"
    base_url = BASE_URL
    source_type = "news_provider"
    content_policy = "excerpt"

    def __init__(self, *, max_feeds: int | None = None, per_feed: int | None = None) -> None:
        self.max_feeds = max_feeds or int(os.getenv("ARAB_FINANCE_MAX_FEEDS", "10"))
        self.per_feed = per_feed or int(os.getenv("ARAB_FINANCE_ARTICLES_PER_FEED", "50"))

    @staticmethod
    def parse_article(
        item: dict[str, str], *, html: str | None, page_url: str, page_status: int | None
    ) -> FetchedArticle | None:
        """Build an article from its page, or from the feed alone without one."""
        title = description = ""
        if html:
            soup = BeautifulSoup(html, "html.parser")

            def meta(name: str) -> str:
                tag = soup.select_one(f"meta[property='{name}']")
                return _clean(str(tag.get("content") or "")) if tag else ""

            title = meta("og:title")
            description = meta("og:description")
        title = (title or item.get("title", "")).split(" | آراب فاينانس", 1)[0].strip()
        if not title:
            return None
        description = description or item.get("summary", "")
        match = ARTICLE_ID_RE.search(item["link"]) or ARTICLE_ID_RE.search(page_url)
        return FetchedArticle(
            external_article_id=match.group(1) if match else None,
            source_url=page_url,
            canonical_url=page_url,
            title_original=title,
            body_original=description or None,
            language="ar",
            # The page's own JSON-LD date is when it was rendered, not published.
            published_at=_feed_date(item) or _parse_date(description),
            raw_metadata={
                "source_adapter": ArabFinanceSource.source_key,
                "arab_finance_feed_url": item["feed_url"],
                "page_status": page_status,
                "discovered_via": "arab_finance_rss",
            },
        )

    def _fetcher(self) -> PageFetcher:
        return PageFetcher(self.name, user_agent=USER_AGENT)

    async def _candidates(
        self, fetcher: PageFetcher, *, cutoff: datetime | None
    ) -> list[dict[str, str]]:
        """Feed items that may be new; items dated before the cutoff are dropped."""
        index = await fetcher.get(RSS_INDEX_URL)
        feeds = _feed_urls(index.text, RSS_INDEX_URL)[: self.max_feeds] if index else []
        candidates: dict[str, dict[str, str]] = {}
        feeds_read = 0
        for feed_url in feeds:
            print(f"Reading Arab Finance RSS: {feed_url}")
            response = await fetcher.get(feed_url)
            if response is None:
                continue
            try:
                items = _feed_items(response.content)
            except ET.ParseError:
                fetcher.record_failure(f"unreadable feed: {feed_url}")
                continue
            feeds_read += 1
            recent = [
                item
                for item in items
                if cutoff is None or (_feed_date(item) or cutoff) >= cutoff
            ]
            for item in recent[: self.per_feed]:
                url = item["link"].replace("http://", "https://")
                candidates.setdefault(url, {**item, "link": url, "feed_url": feed_url})
        if not feeds_read:
            raise SourceFetchError("Arab Finance: no RSS feed could be read")
        return list(candidates.values())

    async def fetch_articles(self, *, since: datetime | None = None) -> list[FetchedArticle]:
        return [
            article
            async for batch in self.iter_batches(since=since)
            for article in batch
        ]

    async def iter_batches(
        self, *, since: datetime | None = None
    ) -> AsyncIterator[list[FetchedArticle]]:
        cutoff = since
        if cutoff and cutoff.tzinfo is None:
            cutoff = cutoff.replace(tzinfo=CAIRO_TZ)
        now = datetime.now(CAIRO_TZ)
        accepted = skipped_undated = skipped_future = skipped_older = feed_only = 0
        batch: list[FetchedArticle] = []
        async with self._fetcher() as fetcher:
            candidates = await self._candidates(fetcher, cutoff=cutoff)
            # Feeds that failed are lost news; a failed article page is not,
            # because the feed still has its title and date.
            feed_failures = list(fetcher.failures)
            open_pages = True
            for item in candidates:
                response = None
                if open_pages:
                    try:
                        response = await fetcher.get(item["link"])
                    except SourceFetchError as exc:
                        print(f"{exc}; using feed summaries for the rest")
                        open_pages = False
                if response is None:
                    feed_only += 1
                article = await asyncio.to_thread(
                    self.parse_article,
                    item,
                    html=response.text if response else None,
                    page_url=str(response.url) if response else item["link"],
                    page_status=response.status_code if response else None,
                )
                if article is None:
                    continue
                if cutoff and article.published_at is None:
                    skipped_undated += 1
                    print(f"Arab Finance: skipping undated article {article.source_url}")
                    continue
                if article.published_at and article.published_at > now:
                    skipped_future += 1
                    print(f"Arab Finance: skipping future-dated article {article.source_url}")
                    continue
                if cutoff and article.published_at < cutoff:
                    skipped_older += 1
                    continue
                accepted += 1
                batch.append(article)
                print(f"Arab Finance: {article.title_original}")
                if len(batch) >= BATCH_SIZE:
                    yield batch
                    batch = []
        if batch:
            yield batch
        print(
            "Arab Finance summary: "
            f"candidates={len(candidates)} accepted={accepted} feed_only={feed_only} "
            f"undated={skipped_undated} future={skipped_future} "
            f"older_than_cutoff={skipped_older}"
        )
        if feed_failures:
            raise SourceFetchError(
                f"Arab Finance: {len(feed_failures)} feed(s) failed; "
                f"first: {feed_failures[0]}"
            )
