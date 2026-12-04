"""Unit tests for news CLI options."""

from __future__ import annotations

import pytest

from app.news import cli as news_cli


@pytest.mark.asyncio
async def test_news_cli_rejects_non_positive_days() -> None:
    with pytest.raises(ValueError, match="at least 1"):
        await news_cli.main(days=0)
