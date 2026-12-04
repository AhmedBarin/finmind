"""Content rights on article reads, Chroma metadata and Groq-missing 503."""

from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.core import dependencies
from app.news.groq_client import GroqAnalysisError
from app.news.retrieval import _chroma_metadata
from app.news.schemas import NewsArticleRead


def _article(rights: str) -> SimpleNamespace:
    now = datetime(2026, 11, 20, tzinfo=UTC)
    return SimpleNamespace(
        id=uuid4(),
        source_id=uuid4(),
        external_article_id=None,
        source_url="https://example.test/a",
        canonical_url=None,
        title_original="Title",
        title_normalized="title",
        body_original="FULL BODY",
        body_cleaned="FULL BODY",
        body_excerpt="Excerpt",
        language="en",
        published_at=now,
        updated_at_source=None,
        author=None,
        retrieved_at=now,
        content_rights=rights,
        processing_status="processed",
        content_hash=None,
        pipeline_version="v1",
        created_at=now,
        updated_at=now,
    )


@pytest.mark.parametrize(
    ("rights", "body", "excerpt"),
    [
        ("full_text", "FULL BODY", "Excerpt"),
        ("excerpt", None, "Excerpt"),
        ("metadata_only", None, None),
    ],
)
def test_article_bodies_follow_content_rights(rights, body, excerpt):
    read = NewsArticleRead.from_article(_article(rights))
    assert read.body_original == body
    assert read.body_cleaned == body
    assert read.body_excerpt == excerpt


def test_chroma_metadata_drops_empty_lists_and_none():
    cleaned = _chroma_metadata(
        {"a": "x", "tickers": [], "ids": ["1"], "page": None, "n": 0}
    )
    assert cleaned == {"a": "x", "ids": ["1"], "n": 0}


def test_missing_groq_configuration_is_service_unavailable(monkeypatch):
    def unconfigured():
        raise GroqAnalysisError("GROQ_API_KEY is not configured")

    monkeypatch.setattr(dependencies, "NewsAnalysisService", unconfigured)
    with pytest.raises(HTTPException) as caught:
        dependencies.get_news_analysis_service()
    assert caught.value.status_code == 503
