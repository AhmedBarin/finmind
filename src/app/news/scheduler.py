import logging
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from app.news.pipeline import run_news_pipeline

logger = logging.getLogger(__name__)
CAIRO_TZ = ZoneInfo("Africa/Cairo")
scheduler = AsyncIOScheduler(timezone=CAIRO_TZ)


async def run_daily_news_ingestion() -> None:
    """Ingest all sources, analyse pending articles and refresh news signals."""
    try:
        await run_news_pipeline()
    except Exception:
        logger.exception("Scheduled news pipeline failed")


def start_scheduler() -> None:
    if scheduler.running:
        return

    scheduler.add_job(
        run_daily_news_ingestion,
        trigger="cron",
        hour=19,
        minute=0,
        timezone=CAIRO_TZ,
        id="daily_news_ingestion",
        replace_existing=True,
        max_instances=1,
        coalesce=True,
    )
    scheduler.start()
    logger.info("News pipeline scheduled daily at 19:00 Cairo time.")


def stop_scheduler() -> None:
    if scheduler.running:
        scheduler.shutdown(wait=False)
