"""Read-only Playwright probe for one Arab Finance article page.

The probe opens a public article in a real browser so client-side JavaScript can
run. It prints page metadata and a short excerpt only; it never logs in, sends
cookies, writes files, or touches FinMind/PostgreSQL.

Example:
    uv run python scripts/test_arab_finance_browser.py
    uv run python scripts/test_arab_finance_browser.py --url https://www.arabfinance.com/ar/news/50562
"""

from __future__ import annotations

import argparse
import asyncio
import re
import sys

from playwright.async_api import TimeoutError as PlaywrightTimeoutError
from playwright.async_api import async_playwright


DEFAULT_URL = "https://www.arabfinance.com/ar/news/50562"
USER_AGENT = "FinMind-browser-probe/1.0 (+read-only source test)"


def clean(value: str | None) -> str:
    return " ".join((value or "").split())


def likely_article_text(text: str) -> str:
    """Remove common navigation noise and keep a bounded readable excerpt."""
    text = clean(text)
    for marker in ("اشترك الآن", "Subscribe", "جميع الحقوق محفوظة"):
        if marker in text:
            text = text.split(marker, 1)[0]
    # A successful HTTP response can still contain only the site's shell/menu
    # when the article body is hydrated by a protected client-side request.
    navigation_markers = ("تسجيل الدخول", "الأخبار", "ميديا", "لوحات البيانات")
    if sum(marker in text for marker in navigation_markers) >= 2:
        return ""
    return text[:1500]


async def probe(url: str, wait_ms: int) -> int:
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        try:
            context = await browser.new_context(
                locale="ar-EG",
                user_agent=USER_AGENT,
                extra_http_headers={"Accept-Language": "ar,en;q=0.8"},
            )
            page = await context.new_page()
            response = await page.goto(url, wait_until="domcontentloaded", timeout=30_000)
            print(f"Page: {page.url}")
            print(f"HTTP: {response.status if response else '(no response)'}")
            try:
                await page.wait_for_load_state("networkidle", timeout=10_000)
            except PlaywrightTimeoutError:
                print("Network idle timeout: continuing with rendered page")
            if wait_ms:
                await page.wait_for_timeout(wait_ms)

            title = clean(await page.locator("meta[property='og:title']").get_attribute("content"))
            if not title:
                title = clean(await page.title())
            description = clean(
                await page.locator("meta[property='og:description']").get_attribute("content")
            )
            published = ""
            for selector in (
                "meta[property='article:published_time']",
                "meta[name='date']",
                "time[datetime]",
            ):
                locator = page.locator(selector).first
                if await locator.count():
                    published = clean(
                        await locator.get_attribute("content")
                        or await locator.get_attribute("datetime")
                        or await locator.inner_text()
                    )
                    if published:
                        break

            article = page.locator("article").first
            if await article.count():
                body = clean(await article.inner_text())
            else:
                body = clean(await page.locator("body").inner_text())
            excerpt = likely_article_text(body)
            if not excerpt or len(excerpt) < 80:
                excerpt = description

            print(f"Title: {title or '(missing)'}")
            print(f"Published: {published or '(not found)'}")
            print(f"Description: {description or '(missing)'}")
            print(f"Rendered excerpt: {excerpt or '(missing)'}")
            return 0 if title else 2
        finally:
            await browser.close()


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Probe an Arab Finance article in a browser")
    parser.add_argument("--url", default=DEFAULT_URL)
    parser.add_argument("--wait-ms", type=int, default=1000)
    args = parser.parse_args()
    if args.wait_ms < 0:
        parser.error("--wait-ms cannot be negative")
    try:
        return asyncio.run(probe(args.url, args.wait_ms))
    except (OSError, PlaywrightTimeoutError, re.error) as exc:
        print(f"Browser probe failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
