from datetime import UTC, datetime

from app.news.schemas import FetchedArticle
from app.news.sources.daily_news_preview import DailyNewsPreviewSource


def article(title: str, body: str) -> FetchedArticle:
    return FetchedArticle(
        external_article_id=None,
        source_url="https://dailynewsegypt.com/example",
        title_original=title,
        body_original=body,
        language="en",
    )


def test_daily_news_preview_uses_title_or_repeated_body_match():
    assert DailyNewsPreviewSource.matches_ticker(
        article("CIB reports growth", "unrelated"), "COMI"
    )
    assert DailyNewsPreviewSource.matches_ticker(
        article("Market update", "CIB and CIB results"), "COMI"
    )
    assert not DailyNewsPreviewSource.matches_ticker(
        article("Market update", "CIB mentioned once"), "COMI"
    )


def test_preview_extraction_keeps_source_url_and_body():
    html = """
    <html><head><meta property='og:title' content='CIB results improve'/>
    <meta property='article:published_time' content='2026-11-15T10:00:00+02:00'/></head>
    <body><article><p>CIB reported strong results and CIB expanded lending. The bank said revenue and profitability improved during the reporting period with stronger deposits and customer lending growth.</p></article></body></html>
    """
    result = DailyNewsPreviewSource.extract_article(
        html, "https://dailynewsegypt.com/example"
    )
    assert result is not None
    assert result.title_original == "CIB results improve"
    assert "strong results" in (result.body_original or "")
    assert result.published_at is not None


def test_url_date_is_used_when_page_metadata_is_missing():
    result = article("CIB results", "CIB reported results and CIB expanded lending")
    published_at, source = DailyNewsPreviewSource.resolve_published_at(
        article=result,
        api_date=None,
        url="https://dailynewsegypt.com/2024/05/09/cib-results/",
        now=datetime(2026, 11, 21, tzinfo=UTC),
    )
    assert published_at == datetime(2024, 5, 8, 22, tzinfo=UTC)
    assert source == "url"


def test_wordpress_date_is_used_when_url_date_is_unavailable():
    result = article("CIB results", "CIB reported results and CIB expanded lending")
    published_at, source = DailyNewsPreviewSource.resolve_published_at(
        article=result,
        api_date="2026-11-10T12:00:00Z",
        url="https://dailynewsegypt.com/cib-results/",
        now=datetime(2026, 11, 21, tzinfo=UTC),
    )
    assert published_at == datetime(2026, 11, 10, 12, tzinfo=UTC)
    assert source == "wordpress_api"


def test_url_date_wins_when_page_metadata_is_inconsistent():
    result = article(
        "CIB results", "CIB reported results and CIB expanded lending"
    ).model_copy(update={"published_at": datetime(2026, 11, 20, 12, 49, tzinfo=UTC)})
    published_at, source = DailyNewsPreviewSource.resolve_published_at(
        article=result,
        api_date="2026-11-20T12:49:11Z",
        url="https://dailynewsegypt.com/2026/11/10/cib-results/",
        now=datetime(2026, 11, 21, tzinfo=UTC),
    )
    assert published_at == datetime(2026, 11, 9, 22, tzinfo=UTC)
    assert source == "url"


def test_page_metadata_is_preferred_and_future_dates_are_rejected():
    result = article(
        "CIB results", "CIB reported results and CIB expanded lending"
    ).model_copy(update={"published_at": datetime(2026, 11, 15, 10, tzinfo=UTC)})
    published_at, source = DailyNewsPreviewSource.resolve_published_at(
        article=result,
        api_date="2026-11-20T12:00:00Z",
        url="https://dailynewsegypt.com/cib-results/",
        now=datetime(2026, 11, 21, tzinfo=UTC),
    )
    assert published_at == datetime(2026, 11, 15, 10, tzinfo=UTC)
    assert source == "page_metadata"

    future = result.model_copy(
        update={"published_at": datetime(2027, 1, 1, tzinfo=UTC)}
    )
    published_at, source = DailyNewsPreviewSource.resolve_published_at(
        article=future,
        api_date=None,
        url="https://dailynewsegypt.com/cib-results/",
        now=datetime(2026, 11, 21, tzinfo=UTC),
    )
    assert published_at is None
    assert source == "future_date"


def test_extract_article_prefers_entry_content_and_strips_footer_boilerplate():
    html = """
    <html><head><meta property='og:title' content='EFG Holding Q3 results'/>
    <meta property='article:published_time' content='2026-11-18T10:00:00+02:00'/></head>
    <body>
      <main>
        <div class='breadcrumb'>Business Egypt</div>
        <article>
          <div class='entry-content'>
            <p>EFG Holding reported a 5% rise in Q3 revenue to EGP 6.7bn across operations, supported by solid growth at Valu and brokerage commissions.</p>
            <p>To follow Daily News Egypt on WhatsApp press here</p>
            <p>TAQA Arabia sets up joint venture in Saudi Arabia</p>
            <p>TAGGED: EFG Holding</p>
          </div>
          <div class='related'>You Might Also Like Egypt approves TMG 506-acre project</div>
        </article>
      </main>
    </body></html>
    """
    result = DailyNewsPreviewSource.extract_article(
        html, "https://dailynewsegypt.com/2026/11/18/efg-holding/"
    )
    assert result is not None
    body = result.body_original or ""
    assert "EFG Holding reported a 5% rise" in body
    assert "WhatsApp" not in body
    assert "TAQA Arabia" not in body
    assert "You Might Also Like" not in body
    assert "TMG" not in body


def test_matches_ticker_requires_uppercase_for_ticker_symbol():
    assert not DailyNewsPreviewSource.matches_ticker(
        article("Middle East diplomatic talks", "Middle East tensions and East Cairo"),
        "EAST",
    )
    assert DailyNewsPreviewSource.matches_ticker(
        article("Eastern Company posts Q3 update", "Revenue rose."),
        "EAST",
    )
    assert DailyNewsPreviewSource.matches_ticker(
        article("EGX wrap: EAST leads gainers", "Market closed higher."),
        "EAST",
    )
