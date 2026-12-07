from datetime import datetime

from app.news.sources.arab_finance import _feed_items, _feed_urls, _parse_date


def test_arab_finance_discovers_distinct_feed_urls():
    html = """
    <a href='/ar/rss/rssbycat/1'>اقتصاد</a>
    <a href='/ar/rss/rssbycat/2'>مال وبنوك</a>
    <a href='/ar/RSS/RSSList'>index</a>
    """
    assert _feed_urls(html, "https://admin.arabfinance.com/ar/RSS/RSSList") == [
        "https://admin.arabfinance.com/ar/rss/rssbycat/1",
        "https://admin.arabfinance.com/ar/rss/rssbycat/2",
    ]


def test_arab_finance_parses_rss_link_and_summary():
    body = """<?xml version='1.0'?><rss><channel><item>
      <guid>50562</guid><title>خبر اختبار</title>
      <link>http://arabfinance.com/ar/news/newdetails/50562</link>
      <description>ملخص</description>
    </item></channel></rss>""".encode()
    assert _feed_items(body) == [
        {
            "title": "خبر اختبار",
            "link": "http://arabfinance.com/ar/news/newdetails/50562",
            "description": "ملخص",
            "summary": "ملخص",
        }
    ]


def test_arab_finance_parses_arabic_date():
    value = _parse_date("الأحد 6 ديسمبر 2026")
    assert value is not None
    assert value.date() == datetime(2026, 12, 6).date()
