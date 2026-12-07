"""Run the news pipeline by hand: ingest, analyse pending articles, refresh signals.

``--source`` ingests one source only; ``--days N`` ingests the last N days instead
of everything since the last successful run; ``--skip-analysis`` stops after
ingestion.
"""

import argparse
import asyncio
from datetime import UTC, datetime, timedelta

from app.db.session import SessionLocal, engine
from app.news.pipeline import NewsPipelineSummary, run_news_pipeline


class _OneSourceRegistry:
    def __init__(self, registry, source_key: str) -> None:
        self._source = registry.get(source_key)

    def all(self):
        return (self._source,)

    def get(self, source_key: str):
        return self._source


async def main(
    source_key: str | None = None,
    *,
    skip_analysis: bool = False,
    days: int | None = None,
    analyze: bool = True,
    analyze_only: bool = False,
    reindex: bool = False,
    limit: int | None = None,
) -> NewsPipelineSummary | None:
    if days is not None and days < 1:
        raise ValueError("days must be at least 1")

    from app.core.dependencies import get_news_retrieval_indexer
    from app.news.service import NewsService
    from app.news.sources.registry import create_default_registry

    registry = create_default_registry()
    news_service = NewsService(
        session_factory=SessionLocal,
        registry=_OneSourceRegistry(registry, source_key) if source_key else registry,
        retrieval_indexer=get_news_retrieval_indexer(),
    )
    try:
        if reindex:
            indexed, skipped = await news_service.reindex_articles()
            print("\n=== Reindex summary ===")
            print(f"Indexed: {indexed}")
            print(f"Skipped/Failed: {skipped}")
            return None

        if analyze_only:
            analyzed, failed = await news_service.analyze_unanalyzed_articles(
                limit=limit if limit is not None else 100
            )
            print("\n=== Analysis summary ===")
            print(f"Analyzed: {analyzed}")
            print(f"Failed: {failed}")
            return None

        summary = await run_news_pipeline(
            SessionLocal,
            news_service=news_service,
            batch_limit=0 if (skip_analysis or not analyze) else limit,
            since=datetime.now(UTC) - timedelta(days=days) if days is not None else None,
        )
    finally:
        await engine.dispose()
    print("\n=== News pipeline summary ===")
    print(f"Saved per source: {summary.ingested}")
    print(f"Failed sources: {summary.ingestion_failures or 'none'}")
    print(
        f"Analysed: {summary.analyzed}  partial: {summary.partial}  "
        f"failed: {summary.analysis_failed}"
    )
    if summary.analysis_skipped_reason:
        print(f"Analysis skipped: {summary.analysis_skipped_reason}")
    print(f"Company signals updated: {summary.signals_updated}")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Run FinMind news ingestion, analysis, and vector reindexing"
    )
    parser.add_argument(
        "--source",
        choices=("mubasher", "daily_news_egypt", "arab_finance", "egx", "fra"),
        help="Ingest one source only; omit it to run all registered sources.",
    )
    parser.add_argument(
        "--skip-analysis",
        "--no-analyze",
        dest="skip_analysis",
        action="store_true",
        help="Ingest and link only without running automatic article classification.",
    )
    parser.add_argument(
        "--analyze-only",
        action="store_true",
        help="Skip scraping and only classify existing unanalyzed linked articles.",
    )
    parser.add_argument(
        "--days",
        type=int,
        default=None,
        help="Ingest the last N days (default: since the last successful run).",
    )
    parser.add_argument(
        "--reindex",
        action="store_true",
        help="Re-index existing PostgreSQL articles into ChromaDB without scraping.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Maximum number of pending articles/links to classify.",
    )
    args = parser.parse_args()
    asyncio.run(
        main(
            args.source,
            skip_analysis=args.skip_analysis,
            days=args.days,
            analyze_only=args.analyze_only,
            reindex=args.reindex,
            limit=args.limit,
        )
    )
