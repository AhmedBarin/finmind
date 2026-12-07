"""Arab Finance RSS source with read-only browser page enrichment.

The feed supplies discoverable article links. Playwright opens each public link
so client-side metadata can be read; only an excerpt is persisted by the source
policy, never subscription cookies or full page markup.
"""

from __future__ import annotations

import os
import re
import xml.etree.ElementTree as ET
from datetime import datetime
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin
from zoneinfo import ZoneInfo

import httpx
from bs4 import BeautifulSoup
from playwright.async_api import async_playwright

from app.news.schemas import FetchedArticle
from app.news.sources.base import NewsSourceAdapter


RSS_INDEX_URL = "https://admin.arabfinance.com/ar/RSS/RSSList"
BASE_URL = "https://www.arabfinance.com"
CAIRO_TZ = ZoneInfo("Africa/Cairo")
USER_AGENT = "FinMind-ArabFinance/1.0 (+read-only RSS source)"
ARABIC_MONTHS = {
    "يناير": 1, "فبراير": 2, "مارس": 3, "أبريل": 4, "ابريل": 4,
    "مايو": 5, "يونيو": 6, "يوليو": 7, "أغسطس": 8, "اغسطس": 8,
    "سبتمبر": 9, "أكتوبر": 10, "اكتوبر": 10, "نوفمبر": 11, "ديسمبر": 12,
}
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


class ArabFinanceSource(NewsSourceAdapter):
    source_key = "arab_finance"
    name = "Arab Finance"
    base_url = BASE_URL
    source_type = "news_provider"
    content_policy = "excerpt"

    def __init__(self, *, max_feeds: int | None = None, per_feed: int | None = None) -> None:
        self.max_feeds = max_feeds or int(os.getenv("ARAB_FINANCE_MAX_FEEDS", "10"))
        self.per_feed = per_feed or int(os.getenv("ARAB_FINANCE_ARTICLES_PER_FEED", "10"))

    async def _page_article(
        self, page, url: str, *, feed_url: str, feed_item: dict[str, str]
    ) -> FetchedArticle | None:
        try:
            response = await page.goto(url, wait_until="domcontentloaded", timeout=30_000)
            try:
                await page.wait_for_load_state("networkidle", timeout=8_000)
            except Exception:
                pass
            title_locator = page.locator("meta[property='og:title']").first
            title = _clean(await title_locator.get_attribute("content"))
            title = title or _clean(await page.title()) or feed_item.get("title", "")
            description_locator = page.locator("meta[property='og:description']").first
            description = _clean(await description_locator.get_attribute("content"))
            description = description or feed_item.get("summary", "")
            published = None
            for selector in (
                "meta[property='article:published_time']",
                "meta[name='date']",
                "time[datetime]",
            ):
                locator = page.locator(selector).first
                if await locator.count():
                    published = _parse_date(
                        await locator.get_attribute("content")
                        or await locator.get_attribute("datetime")
                        or await locator.inner_text()
                    )
                    if published:
                        break
            if published is None:
                published = _parse_date(description)
            if published is None:
                published = _parse_date(feed_item.get("pubdate") or feed_item.get("published"))
            if title == "":
                return None
            match = ARTICLE_ID_RE.search(feed_item.get("link", "")) or ARTICLE_ID_RE.search(url)
            if " | آراب فاينانس" in title:
                title = title.split(" | آراب فاينانس", 1)[0].strip()
            return FetchedArticle(
                external_article_id=match.group(1) if match else None,
                source_url=str(page.url),
                canonical_url=str(page.url),
                title_original=title,
                body_original=description or None,
                language="ar",
                published_at=published,
                raw_metadata={
                    "source_adapter": self.source_key,
                    "arab_finance_feed_url": feed_url,
                    "page_status": response.status if response else None,
                    "discovered_via": "arab_finance_rss",
                },
            )
        except Exception as exc:
            print(f"Arab Finance article failed: {url} ({exc})")
            return None

    async def fetch_articles(self, *, since: datetime | None = None) -> list[FetchedArticle]:
        cutoff = since
        if cutoff and cutoff.tzinfo is None:
            cutoff = cutoff.replace(tzinfo=CAIRO_TZ)
        headers = {
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/rss+xml,application/xml;q=0.9,*/*;q=0.8",
        }
        async with httpx.AsyncClient(headers=headers, follow_redirects=True, timeout=30) as client:
            index = await client.get(RSS_INDEX_URL)
            index.raise_for_status()
            feeds = _feed_urls(index.text, RSS_INDEX_URL)[: self.max_feeds]
            candidates: list[tuple[str, dict[str, str]]] = []
            seen: set[str] = set()
            for feed_url in feeds:
                print(f"Reading Arab Finance RSS: {feed_url}")
                response = await client.get(feed_url)
                response.raise_for_status()
                for item in _feed_items(response.content)[: self.per_feed]:
                    url = item["link"].replace("http://", "https://")
                    if url not in seen:
                        seen.add(url)
                        candidates.append((feed_url, {**item, "link": url}))

        articles: list[FetchedArticle] = []
        now = datetime.now(CAIRO_TZ)
        skipped_no_page = 0
        skipped_undated = 0
        skipped_future = 0
        skipped_older = 0
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch(headless=True)
            try:
                context = await browser.new_context(locale="ar-EG", user_agent=USER_AGENT)
                page = await context.new_page()
                for feed_url, item in candidates:
                    article = await self._page_article(page, item["link"], feed_url=feed_url, feed_item=item)
                    if not article:
                        skipped_no_page += 1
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
                    articles.append(article)
                    print(f"Arab Finance: {article.title_original}")
            finally:
                await browser.close()
        print(
            "Arab Finance summary: "
            f"candidates={len(candidates)} accepted={len(articles)} "
            f"no_page={skipped_no_page} undated={skipped_undated} "
            f"future={skipped_future} older_than_cutoff={skipped_older}"
        )
        return articles
