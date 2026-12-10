import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agents.news_agent.schemas import (
    CompanyNewsRequest,
    NewsToolArticle,
    NewsToolData,
    RecentNewsRequest,
    SearchNewsRequest,
)
from app.news.linking import match_companies
from app.news.models import NewsArticle, NewsSource
from app.news.processor import NewsProcessor
from app.news.repository import NewsRepository
from app.news.retrieval import NewsRetrievalIndexer
from app.news.schemas import FetchedArticle
from app.news.sources.http import SourceFetchError
from app.news.sources.registry import SourceRegistry
from app.news.tool_repository import NewsToolRepository, ToolArticleRow

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class IngestionSummary:
    source_key: str
    fetched: int
    saved: int
    duplicates: int
    failed: int
    run_id: UUID


@dataclass
class _ItemCounts:
    seen: int = 0
    saved: int = 0
    duplicates: int = 0
    failed: int = 0


class NewsService:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        registry: SourceRegistry,
        retrieval_indexer: NewsRetrievalIndexer | None = None,
    ) -> None:
        self.session_factory = session_factory
        self.registry = registry
        self.repository = NewsRepository()
        self.processor = NewsProcessor()
        self.tool_repository = NewsToolRepository()
        self.retrieval_indexer = retrieval_indexer

    async def ingest_source(
        self,
        source_key: str,
        *,
        since: datetime | None = None,
    ) -> IngestionSummary:
        adapter = self.registry.get(source_key)

        async with self.session_factory() as session, session.begin():
            source = await self.repository.get_or_create_source(
                session,
                source_key=adapter.source_key,
                name=adapter.name,
                source_type=adapter.source_type,
                base_url=adapter.base_url,
                content_policy=adapter.content_policy,
            )
            run = await self.repository.create_ingestion_run(
                session,
                source_id=source.id,
            )
            run_id = run.id
            source_id = source.id

        counts = _ItemCounts()
        incomplete: SourceFetchError | None = None

        try:
            try:
                async for batch in adapter.iter_batches(since=since):
                    if batch:
                        await self._store_batch(
                            source_id=source_id, articles=batch, counts=counts
                        )
            except SourceFetchError as exc:
                if not counts.seen:
                    raise
                # Keep what was saved. A "partial" run does not move the
                # starting point, so the next run covers this period again.
                incomplete = exc
                logger.warning("News source %s was incomplete: %s", source_key, exc)

            async with self.session_factory() as session, session.begin():
                await self.repository.finish_ingestion_run(
                    session,
                    run_id=run_id,
                    status="partial" if counts.failed or incomplete else "success",
                    items_seen=counts.seen,
                    items_new=counts.saved,
                    items_duplicate=counts.duplicates,
                    items_failed=counts.failed,
                    error_code=type(incomplete).__name__ if incomplete else None,
                    error_summary=str(incomplete)[:1000] if incomplete else None,
                )

        except Exception as exc:
            async with self.session_factory() as session, session.begin():
                await self.repository.finish_ingestion_run(
                    session,
                    run_id=run_id,
                    status="failed",
                    items_seen=counts.seen,
                    items_new=counts.saved,
                    items_duplicate=counts.duplicates,
                    items_failed=counts.failed,
                    error_code=type(exc).__name__,
                    error_summary=str(exc)[:1000],
                )
            raise

        return IngestionSummary(
            source_key=source_key,
            fetched=counts.seen,
            saved=counts.saved,
            duplicates=counts.duplicates,
            failed=counts.failed,
            run_id=run_id,
        )

    async def _store_batch(
        self,
        *,
        source_id: UUID,
        articles: list[FetchedArticle],
        counts: _ItemCounts,
    ) -> None:
        """Save, link and index one batch of articles in its own transaction."""
        saved = duplicates = failed = 0
        async with self.session_factory() as session, session.begin():
            source = await session.get(NewsSource, source_id)
            if source is None:
                raise LookupError(f"News source not found after creation: {source_id}")

            aliases = await self.repository.list_verified_company_aliases(session)

            for article in articles:
                body_cleaned = self.processor.clean_body(article.body_original)
                title_normalized = self.processor.normalize_title(
                    article.title_original
                )
                body_excerpt = self.processor.make_excerpt(body_cleaned)
                content_hash = self.processor.content_hash(body_cleaned)

                try:
                    async with session.begin_nested():
                        inserted = await self.repository.save_article(
                            session,
                            source=source,
                            article=article,
                            title_normalized=title_normalized,
                            body_cleaned=body_cleaned,
                            body_excerpt=body_excerpt,
                            content_hash=content_hash,
                        )

                        article_id = await self.repository.find_article_id(
                            session,
                            source=source,
                            article=article,
                            content_hash=content_hash,
                        )
                        if article_id is None:
                            raise LookupError(
                                "Could not find the stored article after save."
                            )

                        text_parts = [article.title_original]
                        if (
                            source.content_policy == "full_text"
                            and body_cleaned
                        ):
                            text_parts.append(body_cleaned)
                        elif (
                            source.content_policy == "excerpt" and body_excerpt
                        ):
                            text_parts.append(body_excerpt)

                        context_tickers = list(
                            dict.fromkeys(
                                [
                                    *article.raw_metadata.get(
                                        "mubasher_listing_tickers", []
                                    ),
                                    *article.raw_metadata.get(
                                        "daily_news_listing_tickers", []
                                    ),
                                ]
                            )
                        )

                        matches = match_companies(
                            "\n".join(text_parts),
                            aliases,
                            context_tickers=context_tickers,
                        )

                        await self.repository.upsert_article_company_links(
                            session,
                            article_id=article_id,
                            matches=matches,
                        )

                        if self.retrieval_indexer is not None:
                            stored_article = await session.get(
                                NewsArticle, article_id
                            )
                            confirmed_tickers = [
                                match.ticker
                                for match in matches
                                if match.status == "confirmed"
                            ]
                            confirmed_company_ids = [
                                str(match.company_id)
                                for match in matches
                                if match.status == "confirmed"
                            ]
                            if stored_article is not None:
                                index_result = (
                                    self.retrieval_indexer.index_article(
                                        article=stored_article,
                                        source_name=source.name,
                                        ticker_links=confirmed_tickers,
                                        company_ids=confirmed_company_ids,
                                    )
                                )
                                if index_result.status != "ok":
                                    logger.warning(
                                        "News article %s was not indexed: %s",
                                        article_id,
                                        index_result.error
                                        or index_result.skipped_reason,
                                    )

                except Exception:
                    failed += 1
                    logger.exception(
                        "Could not store or link article from source %s",
                        source.source_key,
                    )
                    continue

                if inserted:
                    saved += 1
                else:
                    duplicates += 1

        # Counted only after the commit, so the run never reports unsaved items.
        counts.seen += len(articles)
        counts.saved += saved
        counts.duplicates += duplicates
        counts.failed += failed

    async def analyze_unanalyzed_articles(
        self,
        *,
        limit: int = 50,
        delay_seconds: float = 4.0,
    ) -> tuple[int, int]:
        """Classify confirmed article-company links that do not have a NewsAnalysis row yet."""
        from sqlalchemy import and_, select

        from app.core.config import settings
        from app.core.llm_provider import news_analysis_endpoints
        from app.news.analysis_service import NewsAnalysisService
        from app.news.models import ArticleCompanyLink, NewsAnalysis

        if not news_analysis_endpoints(settings):
            logger.info("Skipping automatic news analysis: no LLM analysis provider is configured.")
            return 0, 0

        analysis_service = NewsAnalysisService()
        async with self.session_factory() as session:
            stmt = (
                select(ArticleCompanyLink.article_id, ArticleCompanyLink.company_id)
                .join(NewsArticle, NewsArticle.id == ArticleCompanyLink.article_id)
                .outerjoin(
                    NewsAnalysis,
                    and_(
                        NewsAnalysis.article_id == ArticleCompanyLink.article_id,
                        NewsAnalysis.company_id == ArticleCompanyLink.company_id,
                    ),
                )
                .where(
                    ArticleCompanyLink.link_status == "confirmed",
                    NewsAnalysis.id.is_(None),
                )
                .order_by(NewsArticle.published_at.desc().nullslast())
                .limit(limit)
            )
            pending = list((await session.execute(stmt)).all())

        analyzed = 0
        failed = 0
        for index, (article_id, company_id) in enumerate(pending):
            if index > 0 and delay_seconds > 0:
                await asyncio.sleep(delay_seconds)
            try:
                async with self.session_factory() as session:
                    await analysis_service.analyze_article(
                        session,
                        article_id=article_id,
                        company_id=company_id,
                    )
                    await session.commit()
                analyzed += 1
            except Exception:
                failed += 1
                logger.exception(
                    "Could not analyze article %s for company %s",
                    article_id,
                    company_id,
                )
        return analyzed, failed

    async def reindex_articles(self) -> tuple[int, int]:
        """Re-index all stored articles from PostgreSQL into the retrieval vector store."""
        from sqlalchemy import select

        from app.companies.models import Company
        from app.news.models import ArticleCompanyLink

        if self.retrieval_indexer is None:
            raise RuntimeError("News retrieval indexer is not configured.")

        indexed = 0
        skipped_or_failed = 0
        async with self.session_factory() as session:
            articles = list(
                (
                    await session.execute(
                        select(NewsArticle, NewsSource)
                        .join(NewsSource, NewsSource.id == NewsArticle.source_id)
                        .order_by(NewsArticle.published_at.desc().nulls_last())
                    )
                ).all()
            )
            link_rows = list(
                (
                    await session.execute(
                        select(
                            ArticleCompanyLink.article_id,
                            Company.ticker,
                            Company.id,
                        )
                        .join(Company, Company.id == ArticleCompanyLink.company_id)
                        .where(ArticleCompanyLink.link_status == "confirmed")
                    )
                ).all()
            )

        links_by_article: dict[UUID, tuple[list[str], list[str]]] = {}
        for article_id, ticker, company_id in link_rows:
            tickers, ids = links_by_article.setdefault(article_id, ([], []))
            tickers.append(ticker)
            ids.append(str(company_id))

        for article, source in articles:
            tickers, company_ids = links_by_article.get(article.id, ([], []))
            result = self.retrieval_indexer.index_article(
                article=article,
                source_name=source.name,
                ticker_links=tickers,
                company_ids=company_ids,
            )
            if result.status == "ok":
                indexed += 1
            else:
                skipped_or_failed += 1
                logger.warning(
                    "Article %s skipped during reindex: %s",
                    article.id,
                    result.error or result.skipped_reason,
                )
        return indexed, skipped_or_failed

    async def list_articles(
        self,
        *,
        limit: int = 20,
        offset: int = 0,
        source_key: str | None = None,
        since: datetime | None = None,
    ) -> list[NewsArticle]:
        async with self.session_factory() as session:
            return await self.repository.list_articles(
                session,
                limit=limit,
                offset=offset,
                source_key=source_key,
                since=since,
            )

    async def search_news(
        self, session: AsyncSession, request: SearchNewsRequest
    ) -> NewsToolData:
        rows = await self.tool_repository.list_articles(
            session,
            query=request.query,
            company_id=request.company_id,
            tickers=request.tickers,
            start_at=request.start_at,
            end_at=request.end_at,
            event_types=request.event_types,
            directions=request.directions,
            source_types=request.source_types,
            language=request.language,
            limit=request.limit,
        )
        return self._tool_data(rows)

    async def get_recent_news(
        self, session: AsyncSession, request: RecentNewsRequest
    ) -> NewsToolData:
        rows = await self.tool_repository.list_articles(
            session,
            company_id=request.company_id,
            tickers=request.tickers,
            start_at=request.start_at,
            end_at=request.end_at,
            event_types=request.event_types,
            directions=request.directions,
            source_types=request.source_types,
            language=request.language,
            limit=request.limit,
        )
        return self._tool_data(rows)

    async def get_company_news(
        self, session: AsyncSession, request: CompanyNewsRequest
    ) -> NewsToolData:
        company = await self.tool_repository.resolve_company(
            session, ticker=request.ticker, company_id=request.company_id
        )
        if company is None:
            raise LookupError("Company not found")
        rows = await self.tool_repository.list_articles(
            session,
            company_id=company.id,
            start_at=request.start_at,
            end_at=request.end_at,
            event_types=request.event_types,
            directions=request.directions,
            source_types=request.source_types,
            language=request.language,
            limit=request.limit,
        )
        return self._tool_data(rows)

    @staticmethod
    def _tool_data(rows: list[ToolArticleRow]) -> NewsToolData:
        articles = []
        for row in rows:
            article = row.article
            # Full text is deliberately never returned by these bounded tools.
            snippet = article.title_original
            if article.content_rights in {
                "excerpt",
                "full_text",
                "full_text_permitted",
            }:
                snippet = article.body_excerpt or article.title_original
            analysis = row.analysis
            articles.append(
                NewsToolArticle(
                    article_id=article.id,
                    title=article.title_original,
                    published_at=article.published_at,
                    source_name=row.source.name,
                    source_type=row.source.source_type,
                    source_url=article.source_url,
                    language=article.language,
                    content_rights=article.content_rights,
                    snippet=snippet,
                    relevance_score=(analysis.relevance_score if analysis else None),
                    ticker_links=list(row.company_tickers),
                    link_confidence=[
                        link.link_confidence
                        for link in row.links
                        if link.link_confidence is not None
                    ],
                    direction=(analysis.direction if analysis else None),
                    event_type=(analysis.event_type if analysis else None),
                    analysis_status=(
                        analysis.review_status if analysis else "not_analyzed"
                    ),
                    evidence=(analysis.evidence_spans if analysis else []),
                )
            )
        return NewsToolData(
            articles=articles,
            coverage_status="available" if articles else "no_relevant_news",
        )
