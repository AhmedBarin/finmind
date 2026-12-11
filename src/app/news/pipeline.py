"""Scheduled news pipeline: ingest, analyse a bounded batch, refresh signals.

1. Ingest every registered source since its last successful run (fallback:
   the last 26 hours), looking back 14 days at most.
2. Analyse up to ``NEWS_ANALYSIS_BATCH_LIMIT`` pending articles with Groq,
   one analysis per non-rejected company link (at most three per article),
   and set ``processing_status`` to ``processed``, ``partial`` or ``failed``.
   Without a Groq key/model this step is skipped with a warning and articles
   stay ``pending`` for a later run. A Groq outage stops the batch and leaves
   the remaining articles ``pending`` instead of failing them.
3. Recompute the deterministic news signal for every company that received
   a new analysis.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Collection, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import settings
from app.news.groq_client import GroqAnalysisError
from app.news.models import (
    ArticleCompanyLink,
    NewsArticle,
    NewsIngestionRun,
    NewsSource,
)
from app.news.signal_service import NewsSignalService

logger = logging.getLogger(__name__)

SINCE_FALLBACK = timedelta(hours=26)
# A source that has been failing for weeks must not trigger a huge crawl.
MAX_LOOKBACK = timedelta(days=14)
MAX_ANALYSES_PER_ARTICLE = 3

# One pipeline at a time per process (scheduler and internal trigger share it).
pipeline_lock = asyncio.Lock()


@dataclass
class NewsPipelineSummary:
    ingested: dict[str, int] = field(default_factory=dict)
    ingestion_failures: list[str] = field(default_factory=list)
    analyzed: int = 0
    partial: int = 0
    analysis_failed: int = 0
    analysis_skipped_reason: str | None = None
    signals_updated: int = 0


async def last_successful_ingestion(
    session: AsyncSession, source_key: str
) -> datetime | None:
    """Start time of the source's latest successful ingestion run, if any."""
    return await session.scalar(
        select(func.max(NewsIngestionRun.started_at))
        .join(NewsSource, NewsSource.id == NewsIngestionRun.source_id)
        .where(
            NewsSource.source_key == source_key,
            NewsIngestionRun.status == "success",
        )
    )


async def ingest_all_sources(
    news_service: Any,
    session_factory: async_sessionmaker[AsyncSession],
    *,
    now: datetime,
    summary: NewsPipelineSummary,
    since_override: datetime | None = None,
) -> None:
    for source in news_service.registry.all():
        since = since_override
        if since is None:
            async with session_factory() as session:
                since = await last_successful_ingestion(session, source.source_key)
            since = max(since or now - SINCE_FALLBACK, now - MAX_LOOKBACK)
        try:
            result = await news_service.ingest_source(source.source_key, since=since)
        except Exception:
            logger.exception("News ingestion failed for source %s", source.source_key)
            summary.ingestion_failures.append(source.source_key)
            continue
        summary.ingested[source.source_key] = result.saved
        logger.info(
            "News ingestion for %s: fetched=%d saved=%d duplicates=%d failed=%d",
            source.source_key,
            result.fetched,
            result.saved,
            result.duplicates,
            result.failed,
        )


async def analyze_pending_articles(
    session_factory: async_sessionmaker[AsyncSession],
    analysis_service: Any,
    *,
    limit: int,
    summary: NewsPipelineSummary,
    source_ids: Collection[UUID] | None = None,
    article_delay_seconds: float | None = None,
) -> set[UUID]:
    """Analyse pending articles; return the companies that got a new analysis."""
    statement = select(NewsArticle.id).where(NewsArticle.processing_status == "pending")
    if source_ids is not None:
        statement = statement.where(NewsArticle.source_id.in_(list(source_ids)))
    has_company_link = (
        select(ArticleCompanyLink.id)
        .where(
            ArticleCompanyLink.article_id == NewsArticle.id,
            ArticleCompanyLink.link_status != "rejected",
        )
        .exists()
    )
    statement = statement.order_by(
        has_company_link.desc(),
        NewsArticle.published_at.desc().nulls_last(),
        NewsArticle.retrieved_at.desc(),
    ).limit(limit)
    async with session_factory() as session:
        article_ids = list((await session.scalars(statement)).all())

    delay = (
        settings.news_analysis_delay_seconds
        if article_delay_seconds is None
        else max(0.0, article_delay_seconds)
    )
    companies: set[UUID] = set()
    for idx, article_id in enumerate(article_ids):
        async with session_factory() as session:
            links = (
                await session.scalars(
                    select(ArticleCompanyLink)
                    .where(
                        ArticleCompanyLink.article_id == article_id,
                        ArticleCompanyLink.link_status != "rejected",
                    )
                    .order_by(
                        case((ArticleCompanyLink.link_status == "confirmed", 0), else_=1),
                        ArticleCompanyLink.link_confidence.desc().nulls_last(),
                    )
                    .limit(MAX_ANALYSES_PER_ARTICLE)
                )
            ).all()
            targets: list[UUID | None] = [link.company_id for link in links] or [None]

            succeeded = 0
            upstream_down = False
            for company_id in targets:
                try:
                    async with session.begin_nested():
                        await analysis_service.analyze_article(
                            session, article_id=article_id, company_id=company_id
                        )
                except GroqAnalysisError as exc:
                    logger.warning("Groq analysis unavailable, stopping batch: %s", exc)
                    upstream_down = True
                    break
                except Exception:
                    logger.exception(
                        "News analysis failed for article %s company %s",
                        article_id,
                        company_id,
                    )
                    continue
                succeeded += 1
                if company_id is not None:
                    companies.add(company_id)

            if upstream_down and succeeded == 0:
                await session.rollback()
                break

            article = await session.get(NewsArticle, article_id)
            if article is not None:
                if succeeded == len(targets):
                    article.processing_status = "processed"
                    summary.analyzed += 1
                elif succeeded:
                    article.processing_status = "partial"
                    summary.partial += 1
                else:
                    article.processing_status = "failed"
                    summary.analysis_failed += 1
            await session.commit()
            if upstream_down:
                break
            if delay > 0 and idx < len(article_ids) - 1:
                await asyncio.sleep(delay)
    return companies


async def refresh_company_signals(
    session_factory: async_sessionmaker[AsyncSession],
    company_ids: Iterable[UUID],
    *,
    signal_service: NewsSignalService | None = None,
    as_of: datetime | None = None,
) -> int:
    service = signal_service or NewsSignalService()
    updated = 0
    for company_id in company_ids:
        try:
            async with session_factory() as session:
                await service.aggregate_company_signal(
                    session, company_id=company_id, as_of=as_of
                )
                await session.commit()
        except Exception:
            logger.exception("News signal aggregation failed for company %s", company_id)
            continue
        updated += 1
    return updated


def _default_analysis_service() -> Any:
    from app.news.analysis_service import NewsAnalysisService

    return NewsAnalysisService()


async def run_news_pipeline(
    session_factory: async_sessionmaker[AsyncSession] | None = None,
    *,
    news_service: Any = None,
    analysis_service: Any = None,
    signal_service: NewsSignalService | None = None,
    now: datetime | None = None,
    batch_limit: int | None = None,
    since: datetime | None = None,
) -> NewsPipelineSummary:
    if session_factory is None:
        from app.db.session import SessionLocal

        session_factory = SessionLocal
    if news_service is None:
        from app.core.dependencies import get_news_retrieval_indexer
        from app.news.service import NewsService
        from app.news.sources.registry import create_default_registry

        news_service = NewsService(
            session_factory=session_factory,
            registry=create_default_registry(),
            retrieval_indexer=get_news_retrieval_indexer(),
        )
    now = now or datetime.now(UTC)
    summary = NewsPipelineSummary()

    async with pipeline_lock:
        await ingest_all_sources(
            news_service, session_factory, now=now, summary=summary, since_override=since
        )

        limit = (
            settings.news_analysis_batch_limit if batch_limit is None else batch_limit
        )
        if limit <= 0:
            summary.analysis_skipped_reason = "analysis disabled for this run"
        elif analysis_service is None:
            try:
                analysis_service = _default_analysis_service()
            except GroqAnalysisError as exc:
                summary.analysis_skipped_reason = str(exc)
                logger.warning("News analysis skipped: %s", exc)
        companies: set[UUID] = set()
        if limit > 0 and analysis_service is not None:
            companies = await analyze_pending_articles(
                session_factory,
                analysis_service,
                limit=limit,
                summary=summary,
            )
        summary.signals_updated = await refresh_company_signals(
            session_factory, sorted(companies), signal_service=signal_service
        )

    logger.info("News pipeline finished: %s", summary)
    return summary
