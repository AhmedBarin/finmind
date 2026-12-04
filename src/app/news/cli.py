import argparse
import asyncio
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from app.core.dependencies import get_news_retrieval_indexer
from app.db.session import SessionLocal, engine
from app.news.service import NewsService
from app.news.sources.registry import create_default_registry

CAIRO_TZ = ZoneInfo("Africa/Cairo")


async def main(
    source_key: str | None = None,
    *,
    days: int = 3,
    analyze: bool = True,
    analyze_only: bool = False,
    reindex: bool = False,
    limit: int = 100,
) -> None:
    if days < 1:
        raise ValueError("days must be at least 1")
    now = datetime.now(CAIRO_TZ)
    since = now - timedelta(days=days)

    registry = create_default_registry()
    service = NewsService(
        session_factory=SessionLocal,
        registry=registry,
        retrieval_indexer=get_news_retrieval_indexer(),
    )

    try:
        if reindex:
            indexed, skipped = await service.reindex_articles()
            print("\n=== Reindex summary ===")
            print(f"Indexed: {indexed}")
            print(f"Skipped/Failed: {skipped}")
            return

        if not analyze_only:
            sources = registry.all()
            if source_key:
                sources = (registry.get(source_key),)

            for source in sources:
                summary = await service.ingest_source(source.source_key, since=since)
                print("\n=== Ingestion summary ===")
                print(f"Source: {summary.source_key}")
                print(f"Fetched: {summary.fetched}")
                print(f"Saved: {summary.saved}")
                print(f"Duplicates: {summary.duplicates}")
                print(f"Failed: {summary.failed}")
                print(f"Run ID: {summary.run_id}")

        if analyze or analyze_only:
            analyzed, failed = await service.analyze_unanalyzed_articles(limit=limit)
            print("\n=== Analysis summary ===")
            print(f"Analyzed: {analyzed}")
            print(f"Failed: {failed}")

    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run FinMind news ingestion and analysis")
    parser.add_argument(
        "--source",
        choices=("mubasher", "daily_news_egypt"),
        help="Run one source only; omit it to run all registered sources.",
    )
    parser.add_argument(
        "--analyze-only",
        action="store_true",
        help="Skip scraping and only classify existing unanalyzed linked articles.",
    )
    parser.add_argument(
        "--no-analyze",
        action="store_true",
        help="Run ingestion without automatic article classification.",
    )
    parser.add_argument(
        "--days",
        type=int,
        default=3,
        help="Lookback window in days when scraping news (default: 3).",
    )
    parser.add_argument(
        "--reindex",
        action="store_true",
        help="Re-index existing PostgreSQL articles into ChromaDB without scraping.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=100,
        help="Maximum number of unanalyzed article-company links to classify (default: 100).",
    )
    args = parser.parse_args()
    asyncio.run(
        main(
            args.source,
            days=args.days,
            analyze=not args.no_analyze,
            analyze_only=args.analyze_only,
            reindex=args.reindex,
            limit=args.limit,
        )
    )
