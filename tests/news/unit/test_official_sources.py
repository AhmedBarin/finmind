from datetime import datetime

from app.news.sources.official import EgxDisclosureSource, FraNewsSource, _parse_date
from app.news.sources.registry import create_default_registry


def test_official_sources_are_registered_shapes():
    egx = EgxDisclosureSource(page_size=20)
    fra = FraNewsSource(limit=20)
    assert egx.source_key == "egx"
    assert fra.source_key == "fra"
    assert egx.content_policy == "full_text"
    assert fra.content_policy == "full_text"


def test_parse_official_dates():
    assert _parse_date("2026-12-06T18:24:41").date() == datetime(2026, 12, 6).date()
    assert _parse_date("Sunday 6 December 2026").date() == datetime(2026, 12, 6).date()


def test_default_registry_contains_all_five_news_sources():
    assert {source.source_key for source in create_default_registry().all()} == {
        "mubasher", "daily_news_egypt", "arab_finance", "egx", "fra",
    }
