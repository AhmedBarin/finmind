"""Unit tests for LangGraph PostgreSQL and in-memory checkpointer helpers."""

import pytest

from app.investor.checkpointer import (
    create_memory_checkpointer,
    open_postgres_checkpointer,
    postgres_conninfo_from_database_url,
)


def test_postgres_conninfo_converts_asyncpg_scheme() -> None:
    uri = postgres_conninfo_from_database_url(
        "postgresql+asyncpg://finmind:secret@localhost:5432/finmind_db"
    )
    assert uri == "postgresql://finmind:secret@localhost:5432/finmind_db"


def test_postgres_conninfo_accepts_plain_postgres_scheme() -> None:
    uri = postgres_conninfo_from_database_url(
        "postgresql://finmind:secret@localhost:5432/finmind_db"
    )
    assert uri == "postgresql://finmind:secret@localhost:5432/finmind_db"


def test_postgres_conninfo_rejects_empty_or_non_postgres_urls() -> None:
    with pytest.raises(ValueError, match="empty"):
        postgres_conninfo_from_database_url("   ")

    with pytest.raises(ValueError, match="Unsupported"):
        postgres_conninfo_from_database_url("sqlite+aiosqlite:///./test.db")


def test_create_memory_checkpointer() -> None:
    saver = create_memory_checkpointer()
    assert saver is not None


@pytest.mark.asyncio
async def test_open_postgres_checkpointer_uses_checked_pool(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from psycopg.rows import dict_row
    from psycopg_pool import AsyncConnectionPool

    captured: dict[str, object] = {}

    class FakePool:
        check_connection = AsyncConnectionPool.check_connection

        def __init__(self, **kwargs):
            captured["pool_kwargs"] = kwargs

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            captured["closed"] = True

    class FakeSaver:
        def __init__(self, *, conn):
            captured["conn"] = conn

        async def setup(self):
            captured["setup_called"] = True

    monkeypatch.setattr("app.investor.checkpointer.AsyncConnectionPool", FakePool)
    monkeypatch.setattr("app.investor.checkpointer.AsyncPostgresSaver", FakeSaver)

    async with open_postgres_checkpointer(
        "postgresql+asyncpg://finmind:secret@localhost:5432/finmind_db",
        setup=True,
    ) as saver:
        assert isinstance(saver, FakeSaver)

    pool_kwargs = captured["pool_kwargs"]
    assert isinstance(pool_kwargs, dict)
    assert pool_kwargs["conninfo"] == "postgresql://finmind:secret@localhost:5432/finmind_db"
    assert pool_kwargs["check"] is AsyncConnectionPool.check_connection
    assert pool_kwargs["open"] is False
    assert pool_kwargs["kwargs"] == {
        "autocommit": True,
        "prepare_threshold": 0,
        "row_factory": dict_row,
    }
    assert captured["setup_called"] is True
    assert captured["closed"] is True
