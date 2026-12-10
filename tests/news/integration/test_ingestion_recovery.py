"""Batch saving, run statuses and recovery after a restart."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy import delete, select

from app.db.session import SessionLocal, engine
from app.news import pipeline
from app.news import scheduler as news_scheduler
from app.news.models import NewsArticle, NewsIngestionRun, NewsSource
from app.news.repository import INTERRUPTED
from app.news.schemas import FetchedArticle
from app.news.service import NewsService
from app.news.sources.base import NewsSourceAdapter
from app.news.sources.http import SourceFetchError
from app.news.sources.registry import SourceRegistry

pytestmark = pytest.mark.asyncio(loop_scope="module")


@pytest_asyncio.fixture(scope="module", loop_scope="module", autouse=True)
async def dispose_engine_after_module():
    await engine.dispose()
    yield
    await engine.dispose()


class ScriptedSource(NewsSourceAdapter):
    """Yields the given batches; an exception in the script is raised there."""

    name = "Scripted"
    base_url = "https://scripted.example.test"
    source_type = "news_provider"
    content_policy = "full_text"

    def __init__(self, *script):
        self.source_key = f"scripted-{uuid4().hex[:10]}"
        self.script = script

    async def fetch_articles(self, *, since=None):
        raise NotImplementedError

    async def iter_batches(self, *, since=None):
        for step in self.script:
            if isinstance(step, Exception):
                raise step
            yield [
                FetchedArticle(
                    external_article_id=f"{self.source_key}-{name}",
                    source_url=f"{self.base_url}/{self.source_key}/{name}",
                    title_original=f"Article {name}",
                    language="en",
                    published_at=datetime.now(UTC),
                )
                for name in step
            ]


def _service(source):
    registry = SourceRegistry()
    registry.register(source)
    return NewsService(SessionLocal, registry)


async def _stored(source):
    """(saved article titles, latest run) for a source."""
    async with SessionLocal() as session:
        source_id = await session.scalar(
            select(NewsSource.id).where(NewsSource.source_key == source.source_key)
        )
        titles = await session.scalars(
            select(NewsArticle.title_original)
            .where(NewsArticle.source_id == source_id)
            .order_by(NewsArticle.title_original)
        )
        run = await session.scalar(
            select(NewsIngestionRun).where(NewsIngestionRun.source_id == source_id)
        )
        return list(titles), run


async def _last_success(source):
    async with SessionLocal() as session:
        return await pipeline.last_successful_ingestion(session, source.source_key)


async def test_complete_fetch_is_a_success():
    source = ScriptedSource(["a"], [], ["b"])
    summary = await _service(source).ingest_source(source.source_key)

    titles, run = await _stored(source)
    assert (summary.fetched, summary.saved) == (2, 2)
    assert titles == ["Article a", "Article b"]
    assert (run.status, run.items_seen, run.error_code) == ("success", 2, None)
    assert await _last_success(source) == run.started_at


async def test_incomplete_fetch_keeps_its_articles_but_is_retried():
    source = ScriptedSource(["a"], ["b"], SourceFetchError("refused (HTTP 403)"))
    summary = await _service(source).ingest_source(source.source_key)

    titles, run = await _stored(source)
    assert summary.saved == 2
    assert titles == ["Article a", "Article b"]
    assert (run.status, run.error_summary) == ("partial", "refused (HTTP 403)")
    assert await _last_success(source) is None


async def test_fetch_that_reads_nothing_is_a_failure():
    source = ScriptedSource(SourceFetchError("no stock news page could be read"))
    with pytest.raises(SourceFetchError):
        await _service(source).ingest_source(source.source_key)

    titles, run = await _stored(source)
    assert titles == []
    assert (run.status, run.error_code) == ("failed", "SourceFetchError")
    assert await _last_success(source) is None


async def test_unexpected_crash_keeps_earlier_batches():
    source = ScriptedSource(["a"], ValueError("bug"))
    with pytest.raises(ValueError):
        await _service(source).ingest_source(source.source_key)

    titles, run = await _stored(source)
    assert titles == ["Article a"]
    assert (run.status, run.items_new) == ("failed", 1)


async def test_automatic_look_back_is_capped():
    now = datetime.now(UTC)
    source = ScriptedSource()
    async with SessionLocal() as session, session.begin():
        row = NewsSource(
            source_key=source.source_key, name="Old", base_url="https://old.example.test"
        )
        session.add(row)
        await session.flush()
        session.add(
            NewsIngestionRun(
                source_id=row.id, started_at=now - timedelta(days=90), status="success"
            )
        )
    seen = []

    class Service:
        registry = SimpleNamespace(all=lambda: (source,))

        async def ingest_source(self, key, *, since):
            seen.append(since)
            return SimpleNamespace(fetched=0, saved=0, duplicates=0, failed=0)

    summary = pipeline.NewsPipelineSummary()
    await pipeline.ingest_all_sources(Service(), SessionLocal, now=now, summary=summary)
    long_ago = now - timedelta(days=60)
    await pipeline.ingest_all_sources(
        Service(), SessionLocal, now=now, summary=summary, since_override=long_ago
    )
    assert seen == [now - pipeline.MAX_LOOKBACK, long_ago]


@pytest_asyncio.fixture(loop_scope="module")
async def recovery(monkeypatch):
    """Start without running or interrupted runs; capture scheduled jobs."""
    async with SessionLocal() as session, session.begin():
        await session.execute(
            delete(NewsIngestionRun).where(
                (NewsIngestionRun.status == "running")
                | (NewsIngestionRun.error_code == INTERRUPTED)
            )
        )
        source = NewsSource(
            source_key=f"recovery-{uuid4().hex[:10]}",
            name="Recovery",
            base_url="https://recovery.example.test",
        )
        session.add(source)
        await session.flush()
        source_id = source.id
    jobs = []
    monkeypatch.setattr(
        news_scheduler,
        "scheduler",
        SimpleNamespace(add_job=lambda job, **options: jobs.append(options)),
    )

    async def interrupt():
        async with SessionLocal() as session, session.begin():
            run = NewsIngestionRun(source_id=source_id)
            session.add(run)
            await session.flush()
            return run.id

    return jobs, interrupt


async def test_interrupted_run_is_closed_and_rerun_only_once_a_day(recovery):
    jobs, interrupt = recovery
    assert await news_scheduler.recover_interrupted_run() is False

    run_id = await interrupt()
    assert await news_scheduler.recover_interrupted_run() is True
    async with SessionLocal() as session:
        run = await session.get(NewsIngestionRun, run_id)
        assert (run.status, run.error_code) == ("failed", INTERRUPTED)
        assert run.finished_at is not None
    assert len(jobs) == 1 and jobs[0]["trigger"] == "date"

    second_id = await interrupt()
    assert await news_scheduler.recover_interrupted_run() is False
    async with SessionLocal() as session:
        assert (await session.get(NewsIngestionRun, second_id)).status == "failed"
    assert len(jobs) == 1


async def test_recovery_never_blocks_startup():
    def broken():
        raise OSError("database is down")

    assert await news_scheduler.recover_interrupted_run(broken) is False
