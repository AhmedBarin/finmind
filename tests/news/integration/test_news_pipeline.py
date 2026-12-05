"""News pipeline: pending-article analysis, status transitions and since window."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
import pytest_asyncio

from app.companies.models import Company
from app.db.session import SessionLocal, engine
from app.news import pipeline
from app.news.groq_client import GroqAnalysisError
from app.news.models import (
    ArticleCompanyLink,
    NewsArticle,
    NewsIngestionRun,
    NewsSource,
)

pytestmark = pytest.mark.asyncio(loop_scope="module")


@pytest_asyncio.fixture(scope="module", loop_scope="module", autouse=True)
async def dispose_engine_after_module():
    await engine.dispose()
    yield
    await engine.dispose()


async def _source_with_articles(count: int, *, link_first: bool = True):
    token = uuid4().hex[:10]
    async with SessionLocal() as session:
        source = NewsSource(
            source_key=f"pipeline-source-{token}",
            name="Pipeline Source",
            base_url="https://pipeline.example.test",
            content_policy="full_text",
            enabled=True,
        )
        company = Company(ticker=f"P{token[:8]}".upper(), name_en=f"Pipeline {token}")
        session.add_all([source, company])
        await session.flush()
        articles = []
        for index in range(count):
            article = NewsArticle(
                source_id=source.id,
                source_url=f"https://pipeline.example.test/{token}/{index}",
                title_original=f"Article {index}",
                title_normalized=f"article {index}",
                language="en",
                published_at=datetime.now(UTC) - timedelta(hours=index + 1),
                content_rights="full_text",
                processing_status="pending",
            )
            session.add(article)
            articles.append(article)
        await session.flush()
        if link_first:
            session.add(
                ArticleCompanyLink(
                    article_id=articles[0].id,
                    company_id=company.id,
                    ticker_at_analysis=company.ticker,
                    link_method="ticker_match",
                    link_status="confirmed",
                    link_confidence=1.0,
                    relevance_score=1.0,
                )
            )
        await session.commit()
        return source.id, company.id, [article.id for article in articles]


async def _statuses(article_ids):
    async with SessionLocal() as session:
        return [
            (await session.get(NewsArticle, article_id)).processing_status
            for article_id in article_ids
        ]


class FakeAnalysis:
    def __init__(self, fail_for=(), outage=False):
        self.fail_for = set(fail_for)
        self.outage = outage
        self.calls = []

    async def analyze_article(self, session, *, article_id, company_id=None):
        self.calls.append((article_id, company_id))
        if self.outage:
            raise GroqAnalysisError("Groq request failed")
        if article_id in self.fail_for:
            raise ValueError("bad model output")


async def test_pending_articles_are_analysed_and_statuses_recorded():
    source_id, company_id, ids = await _source_with_articles(3)
    fake = FakeAnalysis(fail_for={ids[2]})
    summary = pipeline.NewsPipelineSummary()

    companies = await pipeline.analyze_pending_articles(
        SessionLocal, fake, limit=10, summary=summary, source_ids=[source_id]
    )

    assert await _statuses(ids) == ["processed", "processed", "failed"]
    assert companies == {company_id}
    assert (ids[0], company_id) in fake.calls
    assert (ids[1], None) in fake.calls
    assert (summary.analyzed, summary.analysis_failed) == (2, 1)


async def test_groq_outage_leaves_articles_pending_and_stops_the_batch():
    source_id, _company_id, ids = await _source_with_articles(3)
    fake = FakeAnalysis(outage=True)

    await pipeline.analyze_pending_articles(
        SessionLocal,
        fake,
        limit=10,
        summary=pipeline.NewsPipelineSummary(),
        source_ids=[source_id],
    )

    assert await _statuses(ids) == ["pending", "pending", "pending"]
    assert len(fake.calls) == 1


async def test_since_window_is_the_last_successful_run():
    source_id, _company_id, _ids = await _source_with_articles(1)
    good_start = datetime(2026, 11, 20, 19, tzinfo=UTC)
    async with SessionLocal() as session:
        source = await session.get(NewsSource, source_id)
        session.add_all(
            [
                NewsIngestionRun(
                    source_id=source_id,
                    started_at=good_start,
                    finished_at=good_start + timedelta(minutes=5),
                    status="success",
                ),
                NewsIngestionRun(
                    source_id=source_id,
                    started_at=good_start + timedelta(days=1),
                    finished_at=good_start + timedelta(days=1, minutes=1),
                    status="failed",
                ),
            ]
        )
        await session.commit()
        assert (
            await pipeline.last_successful_ingestion(session, source.source_key)
            == good_start
        )
        assert await pipeline.last_successful_ingestion(session, "no-such-source") is None


async def test_pipeline_skips_analysis_without_groq(monkeypatch):
    def unconfigured():
        raise GroqAnalysisError("GROQ_API_KEY is not configured")

    monkeypatch.setattr(pipeline, "_default_analysis_service", unconfigured)

    class EmptyRegistry:
        def all(self):
            return []

    class FakeNewsService:
        registry = EmptyRegistry()

    summary = await pipeline.run_news_pipeline(
        SessionLocal, news_service=FakeNewsService()
    )

    assert summary.analysis_skipped_reason == "GROQ_API_KEY is not configured"
    assert summary.signals_updated == 0


class _Source:
    def __init__(self, key):
        self.source_key = key


class _FlakyNewsService:
    """Phase 6: the CLI stopped at the first failing source (Mubasher needs a browser)."""

    def __init__(self):
        self.registry = SimpleNamespace(all=lambda: (_Source("broken"), _Source("ok")))
        self.calls = []

    async def ingest_source(self, source_key, *, since):
        self.calls.append(source_key)
        if source_key == "broken":
            raise RuntimeError("browser executable missing")
        return SimpleNamespace(fetched=2, saved=2, duplicates=0, failed=0)


async def test_one_failing_source_does_not_stop_the_others_and_zero_limit_skips_analysis():
    service = _FlakyNewsService()
    fake = FakeAnalysis()

    summary = await pipeline.run_news_pipeline(
        SessionLocal, news_service=service, analysis_service=fake, batch_limit=0
    )

    assert service.calls == ["broken", "ok"]
    assert summary.ingestion_failures == ["broken"]
    assert summary.ingested == {"ok": 2}
    assert fake.calls == []
    assert summary.analysis_skipped_reason == "analysis disabled for this run"
