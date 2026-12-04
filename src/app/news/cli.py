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
) -> NewsPipelineSummary:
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
        summary = await run_news_pipeline(
            SessionLocal,
            news_service=news_service,
            batch_limit=0 if skip_analysis else None,
            since=datetime.now(UTC) - timedelta(days=days) if days else None,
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
    parser = argparse.ArgumentParser(description="Run the FinMind news pipeline")
    parser.add_argument(
        "--source",
        choices=("mubasher", "daily_news_egypt"),
        help="Ingest one source only; omit it to run all registered sources.",
    )
    parser.add_argument(
        "--skip-analysis", action="store_true", help="Ingest and link only."
    )
    parser.add_argument(
        "--days", type=int, help="Ingest the last N days (default: since the last run)."
    )
    args = parser.parse_args()
    asyncio.run(main(args.source, skip_analysis=args.skip_analysis, days=args.days))
