import logging
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.session import SessionLocal
from app.news.pipeline import run_news_pipeline
from app.news.repository import NewsRepository

logger = logging.getLogger(__name__)
CAIRO_TZ = ZoneInfo("Africa/Cairo")
scheduler = AsyncIOScheduler(timezone=CAIRO_TZ)
RERUN_DELAY = timedelta(minutes=2)
RERUN_COOLDOWN = timedelta(hours=24)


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


async def recover_interrupted_run(
    session_factory: async_sessionmaker[AsyncSession] = SessionLocal,
) -> bool:
    """Rerun the pipeline soon if the previous process died during ingestion.

    At most one rerun a day: if the pipeline itself is what kills the server,
    rerunning it after every restart would loop. Never blocks startup.
    """
    now = datetime.now(UTC)
    repository = NewsRepository()
    try:
        async with session_factory() as session, session.begin():
            already_rerun = await repository.interrupted_since(
                session, now - RERUN_COOLDOWN
            )
            interrupted = await repository.close_interrupted_runs(session)
    except Exception:
        logger.exception("Could not check for interrupted news runs")
        return False
    if not interrupted:
        return False
    if already_rerun:
        logger.warning(
            "News run interrupted again within 24 hours; waiting for the daily run."
        )
        return False
    scheduler.add_job(
        run_daily_news_ingestion,
        trigger="date",
        run_date=now + RERUN_DELAY,
        id="interrupted_news_rerun",
        replace_existing=True,
    )
    logger.warning("News run was interrupted by a restart; rerunning in 2 minutes.")
    return True


def stop_scheduler() -> None:
    if scheduler.running:
        scheduler.shutdown(wait=False)
