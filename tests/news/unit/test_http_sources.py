"""Mubasher and Arab Finance over plain HTTP, against canned pages."""

import ast
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest

from app.news.sources import arab_finance, mubasher
from app.news.sources.arab_finance import ArabFinanceSource
from app.news.sources.http import PageFetcher, SourceFetchError
from app.news.sources.mubasher import MubasherSource

pytestmark = pytest.mark.asyncio

BODY = "أعلنت الشركة نتائج أعمالها عن الربع الثالث من العام الجاري. " * 6


def fetcher(handler, name="Test"):
    return PageFetcher(
        name, transport=httpx.MockTransport(handler), retry_delay_seconds=0
    )


async def collect(source, since):
    """Return (articles, error) so tests can check what was kept before a failure."""
    articles = []
    try:
        async for batch in source.iter_batches(since=since):
            articles.extend(batch)
    except SourceFetchError as exc:
        return articles, exc
    return articles, None


# ---------- fetcher ----------


async def test_fetcher_retries_a_server_error_once():
    statuses = iter([503, 200])
    async with fetcher(lambda _: httpx.Response(next(statuses), text="ok")) as pages:
        response = await pages.get("https://x.test/a")
    assert response is not None and response.text == "ok"
    assert pages.failures == []


async def test_fetcher_skips_a_missing_page_without_counting_a_failure():
    async with fetcher(lambda _: httpx.Response(404)) as pages:
        assert await pages.get("https://x.test/a") is None
        pages.raise_if_incomplete()


@pytest.mark.parametrize("status", [403, 429])
async def test_fetcher_stops_at_once_when_the_site_refuses(status):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(status)

    async with fetcher(handler) as pages:
        with pytest.raises(SourceFetchError, match=f"HTTP {status}"):
            await pages.get("https://x.test/a")
    assert len(calls) == 1


async def test_fetcher_stops_after_five_failures_in_a_row():
    def handler(request):
        raise httpx.ConnectTimeout("slow", request=request)

    async with fetcher(handler) as pages:
        for _ in range(4):
            assert await pages.get("https://x.test/a") is None
        with pytest.raises(SourceFetchError, match="5 failed pages in a row"):
            await pages.get("https://x.test/a")


# ---------- Mubasher ----------


def listing(*ids):
    links = "".join(f"<a href='/news/{i}/slug/'>x</a><a href='/news/{i}/slug/'>x</a>" for i in ids)
    return f"<html><body><a href='/about'>about</a>{links}</body></html>"


def article(when: datetime, title="خبر"):
    stamp = when.astimezone(UTC).strftime("%a %b %d %H:%M:%S UTC %Y")
    return (
        f"<html><head><meta property='og:title' content='{title}'></head><body>"
        f"<time itemprop='datePublished' datetime='{stamp}'>x</time>"
        f"<div class='article-content'>{BODY}</div></body></html>"
    )


@pytest.fixture
def mubasher_site(monkeypatch):
    """Serve canned pages by path for two stocks; record the requested paths."""
    monkeypatch.setattr(mubasher, "STOCKS", {"AAA": "A", "BBB": "B"})
    monkeypatch.setattr(MubasherSource, "article_delay_seconds", 0)

    def build(pages):
        requested = []

        def handler(request):
            requested.append(request.url.path)
            page = pages.get(request.url.path, 404)
            if isinstance(page, int):
                return httpx.Response(page)
            return httpx.Response(200, text=page)

        source = MubasherSource()
        monkeypatch.setattr(source, "_fetcher", lambda: fetcher(handler, "Mubasher"))
        return source, requested

    return build


def stock_path(ticker):
    return f"/markets/EGX/stocks/{ticker}/news"


async def test_mubasher_reads_new_articles_and_stops_at_the_first_old_one(mubasher_site):
    now = datetime.now(UTC).replace(microsecond=0)
    recent = now - timedelta(hours=1)
    source, requested = mubasher_site(
        {
            stock_path("AAA"): listing(3, 2, 1),
            stock_path("BBB"): listing(3),
            "/news/3/slug/": article(recent),
            "/news/2/slug/": article(now - timedelta(days=3)),
            "/news/1/slug/": article(now - timedelta(days=4)),
        }
    )

    articles, error = await collect(source, now - timedelta(days=1))

    assert error is None
    assert [a.external_article_id for a in articles] == ["3"]
    assert articles[0].published_at == recent  # exact time, not midnight
    assert articles[0].body_original.startswith("أعلنت الشركة")
    assert articles[0].raw_metadata["mubasher_listing_tickers"] == ["AAA"]
    assert "/news/1/slug/" not in requested
    assert requested.count("/news/3/slug/") == 1


LOCK_NOTICE = "<p>هذا الخبر خاص بخدمة الاخبار المدفوعة من مباشر</p>"


async def test_mubasher_ignores_the_next_article_template_and_related_headlines():
    html = (
        "<meta property='og:title' content='خبر'><article id='1'>"
        f"<div class='article__content-text'>{BODY}</div>"
        "<div class='mi-article__related'>عنوان رياضي لا علاقة له</div></article>"
        f"<article id='{{{{details.article.id}}}}'>{LOCK_NOTICE}</article>"
    )
    parsed = MubasherSource.parse_article(html, "https://old.mubasher.info/news/1/x/")
    assert parsed.body_original == BODY.strip()


async def test_mubasher_keeps_only_metadata_of_a_paywalled_article():
    html = (
        "<meta property='og:title' content='خبر'><article id='1'>"
        f"<div class='article__content-text'>{BODY}</div>{LOCK_NOTICE}</article>"
    )
    parsed = MubasherSource.parse_article(html, "https://old.mubasher.info/news/1/x/")
    assert parsed.title_original == "خبر"
    assert parsed.body_original is None


async def test_mubasher_stops_paging_when_the_site_repeats_the_list(mubasher_site):
    now = datetime.now(UTC)
    source, requested = mubasher_site(
        {
            stock_path("AAA"): listing(1),
            stock_path("BBB"): listing(1),
            "/news/1/slug/": article(now - timedelta(minutes=5)),
        }
    )

    articles, error = await collect(source, now - timedelta(days=1))

    assert error is None and len(articles) == 1
    assert requested.count(stock_path("AAA")) == 2


async def test_mubasher_page_without_links_is_a_failure_not_a_quiet_day(mubasher_site):
    now = datetime.now(UTC)
    login = "<html><title>تسجيل الدخول</title><body></body></html>"
    source, _ = mubasher_site(
        {
            stock_path("AAA"): listing(1),
            stock_path("BBB"): login,
            "/news/1/slug/": article(now - timedelta(minutes=5)),
        }
    )
    articles, error = await collect(source, now - timedelta(days=1))
    assert len(articles) == 1
    assert "no article links" in str(error)

    source, _ = mubasher_site({stock_path("AAA"): login, stock_path("BBB"): login})
    articles, error = await collect(source, now - timedelta(days=1))
    assert articles == [] and error is not None


async def test_mubasher_keeps_articles_read_before_being_refused(mubasher_site):
    now = datetime.now(UTC)
    source, requested = mubasher_site(
        {
            stock_path("AAA"): listing(2, 1),
            "/news/2/slug/": article(now - timedelta(minutes=5)),
            "/news/1/slug/": 403,
        }
    )

    articles, error = await collect(source, now - timedelta(days=1))

    assert [a.external_article_id for a in articles] == ["2"]
    assert "HTTP 403" in str(error)
    assert stock_path("BBB") not in requested


async def test_mubasher_reports_a_site_whose_stock_pages_all_moved(mubasher_site):
    source, _ = mubasher_site({})
    articles, error = await collect(source, datetime.now(UTC) - timedelta(days=1))
    assert articles == []
    assert "no stock news page" in str(error)


# ---------- Arab Finance ----------


def feed(*items):
    entries = "".join(
        f"<item><guid>{i}</guid><link>http://arabfinance.com/ar/news/newdetails/{i}</link>"
        f"<title>عنوان {i}</title><description>ملخص {i}</description>"
        f"<a10:updated>{when.isoformat(timespec='seconds')}</a10:updated></item>"
        for i, when in items
    )
    return (
        "<?xml version='1.0'?><rss xmlns:a10='http://www.w3.org/2005/Atom'>"
        f"<channel>{entries}</channel></rss>"
    )


@pytest.fixture
def arab_finance_site(monkeypatch):
    def build(feeds, article_page):
        opened = []
        index = "".join(f"<a href='/ar/rss/rssbycat/{n}'>f</a>" for n in feeds)

        def handler(request):
            path = request.url.path
            if path == "/ar/RSS/RSSList":
                return httpx.Response(200, text=index)
            if "/rssbycat/" in path:
                body = feeds[int(path.rsplit("/", 1)[1])]
                if isinstance(body, int):
                    return httpx.Response(body)
                return httpx.Response(200, text=body)
            opened.append(path.rsplit("/", 1)[1])
            return article_page(request)

        source = ArabFinanceSource()
        monkeypatch.setattr(source, "_fetcher", lambda: fetcher(handler, "Arab Finance"))
        return source, opened

    return build


def arab_finance_page(_request):
    return httpx.Response(
        200,
        text="<meta property='og:title' content='عنوان كامل | آراب فاينانس'>"
        "<meta property='og:description' content='وصف كامل'>"
        '<script type="application/ld+json">{"datePublished":"2030-01-01T00:00:00Z"}</script>',
    )


async def test_arab_finance_uses_feed_dates_and_never_opens_old_items(arab_finance_site):
    now = datetime.now(arab_finance.CAIRO_TZ).replace(microsecond=0)
    recent = now - timedelta(hours=2)
    source, opened = arab_finance_site(
        {1: feed((11, recent), (10, now - timedelta(days=9))), 2: feed((11, recent))},
        arab_finance_page,
    )

    articles, error = await collect(source, now - timedelta(days=1))

    assert error is None
    assert opened == ["11"]
    assert len(articles) == 1
    assert articles[0].external_article_id == "11"
    assert articles[0].title_original == "عنوان كامل"
    assert articles[0].body_original == "وصف كامل"
    assert articles[0].published_at == recent


@pytest.mark.parametrize("status", [500, 403])
async def test_arab_finance_falls_back_to_the_feed_when_pages_fail(
    arab_finance_site, status
):
    now = datetime.now(arab_finance.CAIRO_TZ)
    source, _ = arab_finance_site(
        {1: feed(*((i, now - timedelta(hours=1)) for i in range(20, 28)))},
        lambda _request: httpx.Response(status),
    )

    articles, error = await collect(source, now - timedelta(days=1))

    assert error is None
    assert len(articles) == 8
    assert articles[0].title_original == "عنوان 20"
    assert articles[0].body_original == "ملخص 20"


async def test_arab_finance_reports_a_failed_feed_but_keeps_the_others(arab_finance_site):
    now = datetime.now(arab_finance.CAIRO_TZ)
    source, _ = arab_finance_site(
        {1: 500, 2: feed((30, now - timedelta(hours=1)))}, arab_finance_page
    )
    articles, error = await collect(source, now - timedelta(days=1))
    assert len(articles) == 1
    assert "1 feed(s) failed" in str(error)

    source, _ = arab_finance_site({1: 500}, arab_finance_page)
    articles, error = await collect(source, now - timedelta(days=1))
    assert articles == []
    assert "no RSS feed" in str(error)


# ---------- deployment ----------


async def test_the_app_never_imports_playwright():
    """The production image has no browser; Playwright is a dev dependency."""
    src = Path(mubasher.__file__).parents[2]
    for path in src.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = (
                [alias.name for alias in node.names]
                if isinstance(node, ast.Import)
                else [node.module or ""]
                if isinstance(node, ast.ImportFrom)
                else []
            )
            assert not any(name.startswith("playwright") for name in names), path
