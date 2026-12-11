"""Plain HTTP page fetching shared by the HTML news sources.

The news job runs inside the web server's container, so sources read the HTML
a site sends instead of starting a browser. A site that refuses us (403/429)
is left alone: no retries, no workarounds.
"""

from __future__ import annotations

import asyncio
import logging
from types import TracebackType

import httpx

logger = logging.getLogger(__name__)

USER_AGENT = "FinMind/1.0 (+read-only news reader)"
TIMEOUT_SECONDS = 30.0
RETRY_DELAY_SECONDS = 2.0
MAX_CONSECUTIVE_FAILURES = 5

_GONE = frozenset({404, 410})
_REFUSED = frozenset({403, 429})


class SourceFetchError(RuntimeError):
    """A source could not be read completely.

    Articles yielded before this error are real and are kept, but the run must
    not count as successful: the next run has to cover the same period again.
    """


class PageFetcher:
    """Fetch pages one at a time and give up early on a site that is failing."""

    def __init__(
        self,
        source_name: str,
        *,
        user_agent: str = USER_AGENT,
        transport: httpx.AsyncBaseTransport | None = None,
        retry_delay_seconds: float = RETRY_DELAY_SECONDS,
    ) -> None:
        self.source_name = source_name
        self.retry_delay_seconds = retry_delay_seconds
        self.failures: list[str] = []
        self._consecutive_failures = 0
        self._client = httpx.AsyncClient(
            headers={"User-Agent": user_agent},
            follow_redirects=True,
            timeout=TIMEOUT_SECONDS,
            transport=transport,
        )

    async def __aenter__(self) -> PageFetcher:
        await self._client.__aenter__()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self._client.__aexit__(exc_type, exc, traceback)

    async def get(self, url: str) -> httpx.Response | None:
        """Return the page, or ``None`` when this page cannot be read.

        Raises ``SourceFetchError`` when the whole source should stop: the site
        refused the request, or too many pages in a row failed.
        """
        problem = ""
        for attempt in range(2):
            if attempt:
                await asyncio.sleep(self.retry_delay_seconds)
            try:
                response = await self._client.get(url)
            except httpx.HTTPError as exc:
                problem = type(exc).__name__
                continue
            status = response.status_code
            if status in _REFUSED:
                raise SourceFetchError(
                    f"{self.source_name} refused the request (HTTP {status}): {url}"
                )
            if status in _GONE:
                self._consecutive_failures = 0
                logger.info("%s page is gone (HTTP %s): %s", self.source_name, status, url)
                return None
            if status < 400:
                self._consecutive_failures = 0
                return response
            problem = f"HTTP {status}"
            if status < 500:
                break
        self.record_failure(f"{problem}: {url}")
        return None

    def record_failure(self, problem: str) -> None:
        """Note an unreadable page; raise once too many fail in a row."""
        logger.warning("%s page failed: %s", self.source_name, problem)
        self.failures.append(problem)
        self._consecutive_failures += 1
        if self._consecutive_failures >= MAX_CONSECUTIVE_FAILURES:
            raise SourceFetchError(
                f"{self.source_name} stopped after {self._consecutive_failures} "
                f"failed pages in a row; last: {problem}"
            )

    def raise_if_incomplete(self) -> None:
        """Report skipped pages once everything else has been fetched."""
        if self.failures:
            raise SourceFetchError(
                f"{self.source_name}: {len(self.failures)} page(s) failed; "
                f"first: {self.failures[0]}"
            )
