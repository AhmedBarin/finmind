"""End-to-end check of the web UI in a real browser.

Opt-in: runs only when FINMIND_E2E_URL points at a running server that serves
the built React app (frontend/dist) and whose database has market data (for
example after scripts/seed_demo_market_data.py).

    FINMIND_E2E_URL=http://127.0.0.1:8000 uv run pytest tests/e2e -q

Set PLAYWRIGHT_CHROMIUM_EXECUTABLE to use an installed Chrome instead of the
Playwright-managed browser.
"""

from __future__ import annotations

import os
import re
import uuid

import pytest

BASE = os.environ.get("FINMIND_E2E_URL")
pytestmark = pytest.mark.skipif(not BASE, reason="FINMIND_E2E_URL is not set")

PAGES = [
    "", "recommendations", "recommendations/evaluate", "recommendations/history",
    "recommendations/stock/COMI", "markets", "markets/COMI", "markets/COMI/technicals",
    "markets/COMI/snapshots", "markets/COMI/news", "markets/COMI/ask", "news",
    "news/search", "news/ask", "assistant", "alerts", "alerts/rules", "profile",
    "profile/constraints", "profile/history", "profile/audit", "profile/learned",
    "preferences",
]
# Expected while optional services (Groq) are not configured, or before a profile exists.
ALLOWED_FAILURES = re.compile(r"status of (404|503)|fonts\.g|ERR_FAILED")


@pytest.fixture(scope="module")
def browser():
    sync_api = pytest.importorskip("playwright.sync_api")
    with sync_api.sync_playwright() as p:
        exe = os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE")
        b = p.chromium.launch(executable_path=exe, args=["--no-sandbox"]) if exe else p.chromium.launch()
        yield b
        b.close()


def _watch(page, errors: list[str]) -> None:
    page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
    page.on(
        "console",
        lambda m: errors.append(m.text) if m.type == "error" and not ALLOWED_FAILURES.search(m.text) else None,
    )


def _settle(page) -> None:
    from playwright.sync_api import TimeoutError as PlaywrightTimeout

    try:
        page.wait_for_load_state("networkidle", timeout=30000)
    except PlaywrightTimeout:
        # An explanation from a local model can take longer than this; the
        # page itself must still have rendered.
        pass
    page.wait_for_function("!document.querySelector('.loading-page')", timeout=15000)


def test_signup_interview_confirm_and_every_screen(browser) -> None:
    page = browser.new_page(viewport={"width": 1440, "height": 1000})
    errors: list[str] = []
    _watch(page, errors)
    page.goto(f"{BASE}/app/")
    page.click('[data-auth="create"]')
    page.fill("#au-name", "E2E Investor")
    page.fill("#au-email", f"e2e-{uuid.uuid4().hex[:8]}@finmind.dev")
    page.fill("#au-pass", "e2e-pass-1234")
    page.click("#au-submit")
    page.wait_for_url(re.compile(r"/app/welcome$"))

    page.goto(f"{BASE}/app/interview")
    _settle(page)
    # The number of questions depends on what the model extracts from each
    # answer, so answer with the first chip until the review is offered.
    for _ in range(10):
        if page.locator("#to-review").count():
            break
        # A local model can take up to its 180 s limit before the keyword
        # extractor takes over.
        with page.expect_response("**/interview/message", timeout=240000):
            page.click("#int-chips [data-opt='0']")
        page.wait_for_function("!document.querySelector('.chat .typing')", timeout=60000)
    page.click("#to-review")
    page.wait_for_url(re.compile(r"/app/review$"))
    _settle(page)
    page.click('[data-chips="excluded_sectors"] [data-sec="Tobacco"]')
    page.click("#rv-confirm")
    page.wait_for_url(re.compile(r"/app/recommendations"), timeout=30000)
    _settle(page)
    assert page.locator("#recs-grid .rcard").count() + page.locator(".li").count() > 0

    for h in PAGES:
        page.goto(f"{BASE}/app/{h}")
        _settle(page)
        assert page.locator(".errorbox").count() == 0, f"error box on /{h}"
        assert page.locator("main h1").count() == 1, f"no page title on /{h}"

    # Create an alert rule, then delete it.
    page.goto(f"{BASE}/app/alerts/rules")
    _settle(page)
    page.click("#rule-new")
    page.click("#rb-save")
    page.wait_for_selector("[data-del]")
    page.click("[data-del]")
    page.click("#modal-ok")
    page.wait_for_selector("text=No rules yet")

    # Edit constraints -> new profile version.
    page.goto(f"{BASE}/app/profile/constraints")
    _settle(page)
    page.click('[data-chips="excluded_sectors"] [data-sec="Energy"]')
    page.click("#cs-save")
    page.click("#modal-ok")
    page.wait_for_url(re.compile(r"/app/profile/history$"))
    _settle(page)
    assert page.locator(".timeline .tl").count() >= 2

    assert errors == []


def test_mobile_layout_and_dark_theme(browser) -> None:
    page = browser.new_page(viewport={"width": 390, "height": 844}, color_scheme="dark")
    errors: list[str] = []
    _watch(page, errors)
    page.goto(f"{BASE}/app/")
    page.click('[data-auth="create"]')
    page.fill("#au-name", "Mobile Investor")
    page.fill("#au-email", f"m-{uuid.uuid4().hex[:8]}@finmind.dev")
    page.fill("#au-pass", "e2e-pass-1234")
    page.click("#au-submit")
    page.wait_for_url(re.compile(r"/app/welcome$"))
    page.goto(f"{BASE}/app/")
    _settle(page)
    assert page.locator(".bottombar").is_visible()
    width = page.evaluate("document.documentElement.scrollWidth")
    assert width <= 392, f"horizontal overflow: {width}px"
    assert errors == []
