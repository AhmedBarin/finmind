"""Read Arab Finance RSS feeds without writing to FinMind or the database.

This is intentionally a probe script. It discovers RSS links from Arab Finance's
RSS page (or accepts a feed URL directly), prints headline metadata, and exits.
It never imports the application database or news pipeline.

Examples
--------
    uv run python scripts/test_arab_finance_rss.py
    uv run python scripts/test_arab_finance_rss.py --rss-url https://example/feed.xml
"""

from __future__ import annotations

import argparse
import sys
import xml.etree.ElementTree as ET
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup


# The public English page has moved in the past; the admin host currently
# serves the Arabic RSS index and advertises the actual XML feed URLs.
RSS_INDEX_URL = "https://admin.arabfinance.com/ar/RSS/RSSList"
USER_AGENT = "FinMind-RSS-Probe/1.0 (+read-only source test)"


def discover_feed_urls(html: str, page_url: str) -> list[str]:
    """Return unique RSS/XML links advertised by the source page."""
    soup = BeautifulSoup(html, "html.parser")
    urls: list[str] = []
    for link in soup.find_all("a", href=True):
        href = str(link["href"]).strip()
        label = link.get_text(" ", strip=True).lower()
        if not href or href.startswith(("javascript:", "#")):
            continue
        if "rss" not in href.lower() and "xml" not in href.lower() and "feed" not in label:
            continue
        absolute = urljoin(page_url, href)
        if absolute.rstrip("/") == page_url.rstrip("/"):
            continue
        if absolute not in urls:
            urls.append(absolute)
    return urls


def xml_text(element: ET.Element | None) -> str:
    return " ".join((element.text or "").split()) if element is not None else ""


def parse_feed(body: bytes) -> list[tuple[str, str, str, str]]:
    """Parse common RSS 2.0 and Atom fields into printable tuples."""
    root = ET.fromstring(body)
    rows: list[tuple[str, str, str, str]] = []
    # RSS 2.0
    for item in root.findall(".//item"):
        title = xml_text(item.find("title"))
        link = xml_text(item.find("link"))
        date = xml_text(item.find("pubDate"))
        summary = xml_text(item.find("description"))
        rows.append((title, date, link, summary))
    if rows:
        return rows
    # Atom (namespace-independent local-name lookup).
    for item in root.iter():
        if item.tag.rsplit("}", 1)[-1] != "entry":
            continue
        title = next((xml_text(x) for x in item if x.tag.rsplit("}", 1)[-1] == "title"), "")
        date = next(
            (xml_text(x) for x in item if x.tag.rsplit("}", 1)[-1] in {"published", "updated"}),
            "",
        )
        link = ""
        for child in item:
            if child.tag.rsplit("}", 1)[-1] == "link":
                link = child.attrib.get("href", "") or xml_text(child)
                if link:
                    break
        summary = next(
            (xml_text(x) for x in item if x.tag.rsplit("}", 1)[-1] in {"summary", "content"}),
            "",
        )
        rows.append((title, date, link, summary))
    return rows


def extract_article_excerpt(html: str) -> tuple[str, str]:
    """Extract a page title and a short readable excerpt from public HTML."""
    soup = BeautifulSoup(html, "html.parser")
    for node in soup(["script", "style", "noscript", "svg"]):
        node.decompose()
    title = ""
    meta = soup.select_one("meta[property='og:title'], meta[name='twitter:title']")
    if meta and meta.get("content"):
        title = " ".join(meta["content"].split())
    if not title and soup.title:
        title = " ".join(soup.title.get_text(" ", strip=True).split())
    description = soup.select_one(
        "meta[name='description'], meta[property='og:description'], meta[name='twitter:description']"
    )
    description_text = " ".join(description.get("content", "").split()) if description else ""
    candidates = soup.select("article, main, [class*='article-body'], [class*='article-content']")
    text = " ".join((candidates[0] if candidates else soup).get_text(" ", strip=True).split())
    # Some pages render the body client-side; the description meta tag is still
    # useful as a rights-safe fallback excerpt.
    if not text or len(text) < 80:
        text = description_text
    return title, text[:1000]


def fetch_article(client: httpx.Client, url: str) -> None:
    if not url:
        return
    try:
        response = client.get(url)
        print(f"   page:      HTTP {response.status_code} | {response.url}")
        response.raise_for_status()
        title, excerpt = extract_article_excerpt(response.text)
        print(f"   page title: {title or '(missing)'}")
        print(f"   excerpt:    {excerpt or '(missing)'}")
    except (httpx.HTTPError, UnicodeError) as exc:
        print(f"   page fetch failed: {exc}")


def fetch(client: httpx.Client, url: str, limit: int, follow_links: bool) -> None:
    print(f"\n=== {url} ===")
    response = client.get(url)
    print(f"HTTP {response.status_code} | content-type={response.headers.get('content-type', '')}")
    response.raise_for_status()
    rows = parse_feed(response.content)
    if not rows:
        print("No RSS/Atom items found.")
        return
    for index, (title, date, link, summary) in enumerate(rows[:limit], start=1):
        print(f"{index}. {title or '(untitled)'}")
        print(f"   published: {date or '(missing)'}")
        print(f"   url:       {link or '(missing)'}")
        if summary:
            print(f"   summary:   {summary[:300]}")
        if follow_links:
            fetch_article(client, link)


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Probe Arab Finance RSS without saving data")
    parser.add_argument("--rss-url", help="A direct RSS/Atom URL; skips feed discovery")
    parser.add_argument("--limit", type=int, default=5, help="Maximum items printed per feed")
    parser.add_argument(
        "--follow-links",
        action="store_true",
        help="Open each RSS article link and print a short page excerpt (still no saving)",
    )
    parser.add_argument(
        "--max-feeds",
        type=int,
        default=None,
        help="Limit discovered feeds (useful for a small read-only probe)",
    )
    args = parser.parse_args()
    if args.limit < 1:
        parser.error("--limit must be at least 1")

    headers = {"User-Agent": USER_AGENT, "Accept": "text/html,application/rss+xml,application/xml;q=0.9,*/*;q=0.8"}
    try:
        with httpx.Client(headers=headers, follow_redirects=True, timeout=20) as client:
            if args.rss_url:
                fetch(client, args.rss_url, args.limit, args.follow_links)
                return 0
            index = client.get(RSS_INDEX_URL)
            print(f"RSS index: HTTP {index.status_code} | {RSS_INDEX_URL}")
            index.raise_for_status()
            feeds = discover_feed_urls(index.text, RSS_INDEX_URL)
            if not feeds:
                print("No RSS links were advertised on the index page.")
                return 2
            print(f"Discovered {len(feeds)} RSS link(s).")
            if args.max_feeds is not None:
                if args.max_feeds < 1:
                    parser.error("--max-feeds must be at least 1")
                feeds = feeds[: args.max_feeds]
            for feed_url in feeds:
                try:
                    fetch(client, feed_url, args.limit, args.follow_links)
                except (httpx.HTTPError, ET.ParseError) as exc:
                    print(f"Feed failed: {exc}")
    except (httpx.HTTPError, ET.ParseError) as exc:
        print(f"RSS probe failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
