"""Read-only official FRA news and EGX disclosure adapters.

Both sites expose public pages/API responses.  The adapters normalize those
responses into the same ``FetchedArticle`` model used by the existing sources;
they do not require login cookies and never write to the sites.
"""

from __future__ import annotations

import os
import re
from datetime import datetime
from urllib.parse import urljoin
from zoneinfo import ZoneInfo

import httpx
from bs4 import BeautifulSoup

from app.news.schemas import FetchedArticle
from app.news.sources.base import NewsSourceAdapter

CAIRO_TZ = ZoneInfo("Africa/Cairo")
EGX_BASE_URL = "https://beta.egx.com.eg"
FRA_BASE_URL = "https://fra.gov.eg"
EGX_SEARCH_URL = f"{EGX_BASE_URL}/api/bff/egx/news-search"
EGX_DISCLOSURE_SECTIONS = [3, 4, 5, 6, 7, 8, 16]
DATE_RE = re.compile(r"\b(\d{1,2})\s+([A-Za-z]+)\s+(20\d{2})\b")
MONTHS = {name: number for number, name in enumerate(
    ("January", "February", "March", "April", "May", "June", "July",
     "August", "September", "October", "November", "December"), 1
)}


def _clean(value: str | None) -> str:
    return " ".join((value or "").split())


def _parse_date(value: object) -> datetime | None:
    text = _clean(str(value) if value is not None else None)
    if not text:
        return None
    iso = text.replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(iso)
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=CAIRO_TZ)
    except ValueError:
        pass
    match = DATE_RE.search(text)
    if not match:
        return None
    month = MONTHS.get(match.group(2))
    if month is None:
        return None
    return datetime(int(match.group(3)), month, int(match.group(1)), tzinfo=CAIRO_TZ)


def _within_cutoff(article: FetchedArticle, since: datetime | None, now: datetime) -> bool:
    if since is None:
        return True
    published = article.published_at
    if published is None:
        return False
    if published.tzinfo is None:
        published = published.replace(tzinfo=CAIRO_TZ)
    return since <= published <= now


class EgxDisclosureSource(NewsSourceAdapter):
    source_key = "egx"
    name = "EGX Disclosures"
    base_url = EGX_BASE_URL
    source_type = "official_disclosure"
    content_policy = "full_text"

    def __init__(self, *, page_size: int | None = None) -> None:
        self.page_size = page_size or int(os.getenv("EGX_DISCLOSURES_PAGE_SIZE", "100"))

    async def fetch_articles(self, *, since: datetime | None = None) -> list[FetchedArticle]:
        now = datetime.now(CAIRO_TZ)
        payload = {
            "marketSessionNews": False,
            "secIds": EGX_DISCLOSURE_SECTIONS,
            "interval": 50,
            "pageNumber": 1,
            "pageSize": self.page_size,
            "count": 50,
        }
        headers = {"Accept": "application/json", "x-egx-bff-request": "1"}
        async with httpx.AsyncClient(headers=headers, timeout=30, follow_redirects=True) as client:
            response = await client.post(EGX_SEARCH_URL, json=payload)
            response.raise_for_status()
            body = response.json()
        items = body.get("data", []) if isinstance(body, dict) else []
        articles: list[FetchedArticle] = []
        for item in items:
            if not isinstance(item, dict):
                continue
            code = item.get("code")
            title = _clean(item.get("heading") or item.get("headingArabic"))
            if not code or not title:
                continue
            published = _parse_date(item.get("dateStamp"))
            article = FetchedArticle(
                external_article_id=str(code),
                source_url=f"{EGX_BASE_URL}/en/news/{code}",
                canonical_url=f"{EGX_BASE_URL}/en/news/{code}",
                title_original=title,
                body_original=item.get("content") or item.get("contentArabic"),
                language="en" if item.get("content") else "ar",
                published_at=published,
                raw_metadata={
                    "source_adapter": self.source_key,
                    "egx_code": str(code),
                    "egx_company_code": item.get("companyCode") or item.get("ticker"),
                    "discovered_via": "egx_bff_news_search",
                },
            )
            if _within_cutoff(article, since, now):
                articles.append(article)
        print(f"EGX disclosures: candidates={len(items)} accepted={len(articles)}")
        return articles


class FraNewsSource(NewsSourceAdapter):
    source_key = "fra"
    name = "FRA News"
    base_url = FRA_BASE_URL
    source_type = "official_regulator"
    content_policy = "full_text"

    def __init__(self, *, limit: int | None = None) -> None:
        self.limit = limit or int(os.getenv("FRA_NEWS_LIMIT", "100"))

    async def fetch_articles(self, *, since: datetime | None = None) -> list[FetchedArticle]:
        now = datetime.now(CAIRO_TZ)
        headers = {"User-Agent": "FinMind-FRA/1.0 (+read-only source)"}
        async with httpx.AsyncClient(headers=headers, timeout=30, follow_redirects=True) as client:
            listing = await client.get(f"{FRA_BASE_URL}/en/news/")
            listing.raise_for_status()
            soup = BeautifulSoup(listing.text, "html.parser")
            candidates: list[tuple[str, str, datetime | None]] = []
            seen: set[str] = set()
            for anchor in soup.select("a[href]"):
                href = str(anchor.get("href", ""))
                if "/fra_news/" not in href:
                    continue
                url = urljoin(FRA_BASE_URL, href)
                if url in seen:
                    continue
                seen.add(url)
                title = _clean(anchor.get_text(" ", strip=True))
                published = _parse_date(title)
                if title and published is None:
                    parent = _clean(anchor.parent.get_text(" ", strip=True) if anchor.parent else "")
                    published = _parse_date(parent)
                candidates.append((url, title, published))
                if len(candidates) >= self.limit:
                    break

            articles: list[FetchedArticle] = []
            for url, listed_title, listed_date in candidates:
                try:
                    page = await client.get(url)
                    page.raise_for_status()
                    page_soup = BeautifulSoup(page.text, "html.parser")
                    title = _clean(
                        (page_soup.select_one("meta[property='og:title']") or {}).get("content")
                    ) or listed_title
                    description = _clean(
                        (page_soup.select_one("meta[property='og:description']") or {}).get("content")
                    )
                    body_node = page_soup.select_one("article") or page_soup.select_one("main")
                    body = _clean(body_node.get_text(" ", strip=True) if body_node else description)
                    published = listed_date or _parse_date(description)
                    article = FetchedArticle(
                        external_article_id=url.rstrip("/").rsplit("/", 1)[-1],
                        source_url=url,
                        canonical_url=url,
                        title_original=title,
                        body_original=body or description or None,
                        language="en",
                        published_at=published,
                        raw_metadata={
                            "source_adapter": self.source_key,
                            "discovered_via": "fra_news_listing",
                        },
                    )
                    if _within_cutoff(article, since, now):
                        articles.append(article)
                except Exception as exc:
                    print(f"FRA article failed: {url} ({exc})")
        print(f"FRA news: candidates={len(candidates)} accepted={len(articles)}")
        return articles
