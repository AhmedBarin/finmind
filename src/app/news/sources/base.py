from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from datetime import datetime

from app.news.schemas import FetchedArticle


class NewsSourceAdapter(ABC):
    """Common interface implemented by each news source adapter."""

    source_key: str
    name: str
    base_url: str
    source_type: str
    content_policy: str

    @abstractmethod
    async def fetch_articles(
        self,
        *,
        since: datetime | None = None,
    ) -> list[FetchedArticle]:
        """Fetch and normalize articles published after the given timestamp."""
        raise NotImplementedError

    async def iter_batches(
        self,
        *,
        since: datetime | None = None,
    ) -> AsyncIterator[list[FetchedArticle]]:
        """Yield articles in groups that are saved as soon as they arrive.

        Sources that open many pages override this, so a crash or a failure
        part-way through only loses the group in progress.
        """
        yield await self.fetch_articles(since=since)
