"""Run the Arab Finance adapter without persistence (manual probe only)."""

from __future__ import annotations

import argparse
import asyncio

from app.news.sources.arab_finance import ArabFinanceSource


async def run(max_feeds: int, per_feed: int) -> None:
    articles = await ArabFinanceSource(max_feeds=max_feeds, per_feed=per_feed).fetch_articles()
    for article in articles:
        print({
            "title": article.title_original,
            "published_at": article.published_at,
            "url": article.source_url,
            "excerpt": article.body_original,
        })


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Probe Arab Finance adapter without DB writes")
    parser.add_argument("--max-feeds", type=int, default=1)
    parser.add_argument("--per-feed", type=int, default=2)
    args = parser.parse_args()
    asyncio.run(run(args.max_feeds, args.per_feed))
