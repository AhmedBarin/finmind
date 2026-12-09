"""Unit tests for the daily market-data scheduler."""

from __future__ import annotations

import asyncio
from zoneinfo import ZoneInfo

import pytest
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

import app.market_data.scheduler as sched_mod
from app.market_data.scheduler import (
    start_market_data_scheduler,
    stop_market_data_scheduler,
)

CAIRO_TZ = ZoneInfo("Africa/Cairo")


class TestMarketDataScheduler:
    def setup_method(self) -> None:
        self.sched = AsyncIOScheduler(timezone=CAIRO_TZ)
        sched_mod.scheduler = self.sched

    def teardown_method(self) -> None:
        if self.sched.running:
            self.sched.shutdown(wait=False)

    @pytest.mark.asyncio
    async def test_schedules_sun_thu_at_15_45_cairo_before_monitoring(self) -> None:
        start_market_data_scheduler(("COMI.CA",))
        job = self.sched.get_job("market_data_daily_ingestion")
        assert job is not None
        assert isinstance(job.trigger, CronTrigger)

        fields = {f.name: str(f) for f in job.trigger.fields}
        assert fields["hour"] == "15"
        assert fields["minute"] == "45"
        assert fields["day_of_week"] == "sun,mon,tue,wed,thu"
        assert job.kwargs == {}

        stop_market_data_scheduler()
        await asyncio.sleep(0.05)
        assert not self.sched.running

    @pytest.mark.asyncio
    async def test_forwards_explicit_custom_fetcher_when_provided(self) -> None:
        custom_fetcher = object()
        start_market_data_scheduler(("COMI.CA",), fetcher=custom_fetcher)  # type: ignore[arg-type]
        job = self.sched.get_job("market_data_daily_ingestion")
        assert job is not None
        assert job.kwargs == {"fetcher": custom_fetcher}

        stop_market_data_scheduler()
        await asyncio.sleep(0.05)
