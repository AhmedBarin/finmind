"""One-time repair for EGX rows ingested before HTML sanitization was added."""

from __future__ import annotations

import asyncio

from sqlalchemy import select

from app.db.session import SessionLocal, engine
from app.news.models import NewsArticle, NewsSource
from app.news.processor import NewsProcessor


async def main() -> None:
    processor = NewsProcessor()
    updated = 0
    async with SessionLocal() as session:
        rows = list(
            (
                await session.scalars(
                    select(NewsArticle)
                    .join(NewsSource, NewsSource.id == NewsArticle.source_id)
                    .where(
                        NewsSource.source_key == "egx",
                        NewsArticle.body_original.ilike("%<%"),
                    )
                )
            ).all()
        )
        for article in rows:
            cleaned = processor.clean_body(article.body_original)
            article.body_original = cleaned
            article.body_cleaned = cleaned
            article.body_excerpt = processor.make_excerpt(cleaned)
            article.content_hash = processor.content_hash(cleaned)
            updated += 1
        await session.commit()
    await engine.dispose()
    print(f"Cleaned {updated} existing EGX article(s).")


if __name__ == "__main__":
    asyncio.run(main())
