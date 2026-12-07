"""Read-only probe for Arab Finance category pages.

This script is only for testing public HTML pages. It prints article metadata and
never writes to PostgreSQL, Chroma, or the FinMind ingestion pipeline. It does
not accept or store login cookies; use the site's RSS/API or obtain permission
before automating subscription-only pages.

Example:
    uv run python scripts/test_arab_finance_pages.py --limit 20
"""

from __future__ import annotations

import argparse
import re
import sys
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup


DEFAULT_URL = "https://admin.arabfinance.com/ar/news/newscategory"
USER_AGENT = "FinMind-page-probe/1.0 (+read-only source test)"
ARTICLE_RE = re.compile(r"/(?:ar|en)/news/newdetails/\d+", re.IGNORECASE)
DATE_RE = re.compile(
    r"(?:20\d{2}[/-]\d{1,2}[/-]\d{1,2}|\d{1,2}[/-]\d{1,2}[/-]20\d{2}|\d+\s*(?:س|د|ث|ساعة|يوم))"
)


def scrape_page(html: str, page_url: str, limit: int) -> list[tuple[str, str, str]]:
    soup = BeautifulSoup(html, "html.parser")
    rows: list[tuple[str, str, str]] = []
    seen: set[str] = set()
    for anchor in soup.find_all("a", href=True):
        href = urljoin(page_url, str(anchor["href"]).strip())
        if not ARTICLE_RE.search(href) or href in seen:
            continue
        title = " ".join(anchor.get_text(" ", strip=True).split())
        if not title:
            continue
        seen.add(href)
        container = anchor
        for _ in range(4):
            if container.parent is None:
                break
            container = container.parent
            text = " ".join(container.get_text(" ", strip=True).split())
            if len(text) > len(title) + 10:
                break
        date_match = DATE_RE.search(text)
        rows.append((title, date_match.group(0) if date_match else "(not found)", href))
        if len(rows) >= limit:
            break
    return rows


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Probe Arab Finance HTML news pages without saving")
    parser.add_argument("--url", default=DEFAULT_URL, help="Public category page URL")
    parser.add_argument("--limit", type=int, default=20, help="Maximum article links to print")
    args = parser.parse_args()
    if args.limit < 1:
        parser.error("--limit must be at least 1")
    try:
        response = httpx.get(
            args.url,
            headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml"},
            follow_redirects=True,
            timeout=20,
        )
        print(f"Page: {response.url}")
        print(f"HTTP {response.status_code} | content-type={response.headers.get('content-type', '')}")
        response.raise_for_status()
        rows = scrape_page(response.text, str(response.url), args.limit)
    except httpx.HTTPError as exc:
        print(f"Page probe failed: {exc}", file=sys.stderr)
        return 1
    print(f"Found {len(rows)} article link(s).")
    for index, (title, date, url) in enumerate(rows, 1):
        print(f"{index}. {title}")
        print(f"   date: {date}")
        print(f"   url:  {url}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
