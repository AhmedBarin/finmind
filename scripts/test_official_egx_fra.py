"""Read-only probe for official EGX and FRA news/disclosure pages.

This script only prints public titles, dates and links. It does not use a login,
write to PostgreSQL, or add anything to the news pipeline.

Example:
    .venv\\Scripts\\python.exe scripts\\test_official_egx_fra.py --limit 20
"""

from __future__ import annotations

import argparse
import asyncio
import re
import sys
from urllib.parse import urljoin

from playwright.async_api import async_playwright


SOURCES = {
    "FRA news": "https://fra.gov.eg/en/news/",
    # The EGX home page only exposes a single "More" link.  The media-center
    # disclosure view is the actual paginated feed and loads its rows via JS.
    "EGX disclosures": "https://beta.egx.com.eg/en/media-center?tab=disclosure",
}
USER_AGENT = "FinMind-official-source-probe/1.0 (+read-only test)"
DATE_RE = re.compile(
    r"(?:\d{1,2}\s+[A-Za-z]+\s+20\d{2}|[A-Za-z]+\s+\d{1,2},\s+20\d{2}|\d{1,2}/\d{1,2}/20\d{2})"
)


def clean(value: str | None) -> str:
    return " ".join((value or "").split())


async def collect(page, source_name: str, url: str, limit: int) -> None:
    print(f"\n=== {source_name} ===")
    response = await page.goto(url, wait_until="domcontentloaded", timeout=30_000)
    try:
        await page.wait_for_load_state("networkidle", timeout=10_000)
    except Exception:
        pass
    # EGX renders the disclosure rows after the initial document load.  Give
    # the client-side request time to finish, then wait until its loading label
    # disappears when possible.
    if "beta.egx.com.eg" in page.url:
        try:
            await page.wait_for_function(
                "!document.body.innerText.includes('Loading news')",
                timeout=20_000,
            )
        except Exception:
            # A slow/blocked API should still produce a diagnostic link dump.
            pass
        await page.wait_for_timeout(2_000)
    print(f"Page: {page.url}")
    print(f"HTTP: {response.status if response else '(no response)'}")

    # EGX's disclosure rows are returned by its public BFF endpoint, not as
    # anchor tags in the HTML. Use the same request shape as the EGX page.
    if source_name == "EGX disclosures":
        api_url = urljoin(page.url, "/api/bff/egx/news-search")
        payload = {
            "marketSessionNews": False,
            "secIds": [3, 4, 5, 6, 7, 8, 16],
            "interval": 50,
            "pageNumber": 1,
            "pageSize": limit,
            "count": 50,
        }
        api_response = await page.request.post(
            api_url,
            data=payload,
            headers={
                "Accept": "application/json",
                # Required by EGX's own frontend BFF client.
                "x-egx-bff-request": "1",
            },
            timeout=30_000,
        )
        print(f"EGX API: {api_url}")
        print(f"EGX API HTTP: {api_response.status}")
        if api_response.ok:
            body = await api_response.json()
            items = body.get("data", []) if isinstance(body, dict) else []
            print(f"EGX API returned {len(items)} item(s).")
            for index, item in enumerate(items[:limit], 1):
                if not isinstance(item, dict):
                    continue
                title = clean(
                    item.get("heading")
                    or item.get("headingArabic")
                    or item.get("title")
                    or item.get("headline")
                    or item.get("name")
                )
                date = clean(
                    item.get("dateStamp")
                    or item.get("publishedAt")
                    or item.get("date")
                    or item.get("timeStamp")
                    or item.get("published_at")
                ) or "(not found)"
                code = item.get("code") or item.get("id") or item.get("newsCode")
                link = item.get("url") or item.get("link")
                if not link and code:
                    link = urljoin(page.url, f"/en/news/{code}")
                print(f"{index}. {title or '(untitled)'}")
                print(f"   date: {date}")
                print(f"   url:  {link or '(not found)'}")
            return
        print("EGX API did not return data; falling back to visible links.")

    rows: list[tuple[str, str, str]] = []
    seen: set[str] = set()
    for anchor in await page.locator("a[href]").all():
        href = await anchor.get_attribute("href")
        title = clean(await anchor.inner_text())
        if not href or not title or len(title) < 12:
            continue
        absolute = urljoin(page.url, href)
        lower = absolute.lower()
        if absolute in seen or absolute.rstrip("/") == page.url.rstrip("/"):
            continue
        if not any(part in lower for part in ("news", "disclos", "announcement", "press")):
            continue
        parent_text = clean(await anchor.locator("xpath=.. ").inner_text())
        date_match = DATE_RE.search(parent_text)
        seen.add(absolute)
        rows.append((title, date_match.group(0) if date_match else "(not found)", absolute))
        if len(rows) >= limit:
            break

    print(f"Found {len(rows)} candidate link(s).")
    for index, (title, date, link) in enumerate(rows, 1):
        print(f"{index}. {title}")
        print(f"   date: {date}")
        print(f"   url:  {link}")


async def run(limit: int) -> None:
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        try:
            context = await browser.new_context(
                locale="en-US",
                user_agent=USER_AGENT,
                extra_http_headers={"Accept-Language": "en,ar;q=0.8"},
            )
            page = await context.new_page()
            for source_name, url in SOURCES.items():
                try:
                    await collect(page, source_name, url, limit)
                except Exception as exc:
                    print(f"Source failed: {exc}")
        finally:
            await browser.close()


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Probe official EGX/FRA sources without saving")
    parser.add_argument("--limit", type=int, default=20)
    args = parser.parse_args()
    if args.limit < 1:
        parser.error("--limit must be at least 1")
    asyncio.run(run(args.limit))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
