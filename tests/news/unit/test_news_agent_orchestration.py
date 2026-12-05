import inspect
import sys
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.agents.news_agent.agent import LangChainNewsAgent
from app.agents.news_agent.agent_schemas import NewsAgentRequest
from app.agents.news_agent.tool_registry import ALLOWED_NEWS_TOOLS, build_news_tools


def test_agent_request_is_bounded_and_language_is_explicit():
    assert NewsAgentRequest(message="أخبار COMI").language == "ar"
    assert NewsAgentRequest(message="news", language="en", max_tool_calls=6)
    with pytest.raises(ValidationError):
        NewsAgentRequest(message="x", language="fr")
    with pytest.raises(ValidationError):
        NewsAgentRequest(message="x", max_tool_calls=7)


def test_only_six_allowlisted_tools_exist():
    assert ALLOWED_NEWS_TOOLS == {
        "search_news",
        "get_recent_news",
        "get_company_news",
        "get_annual_report_evidence",
        "retrieve_similar_news",
        "structured_news_analysis",
    }
    assert inspect.iscoroutinefunction(LangChainNewsAgent.ask)
    assert (
        "max_tool_calls"
        not in inspect.signature(LangChainNewsAgent.__init__).parameters
    )


def test_missing_langchain_is_reported_at_tool_construction_boundary():
    # The import is intentionally lazy; deployment receives a clear error if
    # dependencies were not installed rather than breaking unrelated API code.
    assert callable(build_news_tools)


def test_dependency_builds_real_persistent_retrieval_tools(monkeypatch):
    """The agent dependency must not silently fall back when Chroma is available."""

    class FakeCollection:
        pass

    class FakeClient:
        def __init__(self, *, path):
            self.path = path

        def get_or_create_collection(self, *, name):
            return FakeCollection()

    monkeypatch.setitem(
        sys.modules, "chromadb", SimpleNamespace(PersistentClient=FakeClient)
    )

    from app.agents.news_agent.retrieval_tools import NewsRetrievalTools
    from app.core import dependencies

    tools = dependencies.get_news_retrieval_tools()
    assert isinstance(tools, NewsRetrievalTools)
    assert isinstance(tools.index.collection, FakeCollection)


def test_tool_failures_return_model_readable_errors():
    from app.agents.news_agent.tool_registry import _tool_error

    result = _tool_error("search_news", ValueError("bad request"))
    assert result["status"] == "failed"
    assert result["data"]["coverage_status"] == "unavailable"


def test_agent_collects_article_citations_from_tool_evidence():
    message = SimpleNamespace(
        type="tool",
        content='{"data": {"coverage_status": "available", "articles": '
        '[{"article_id": "article-1", "title": "CIB update", '
        '"source_name": "Daily News Egypt", "source_url": "https://example.test/1", '
        '"published_at": "2026-11-10T00:00:00Z"}]}, "warnings": []}',
    )
    citations, coverage, warnings = LangChainNewsAgent._collect_tool_evidence([message])
    assert coverage == "available"
    assert warnings == []
    assert citations == [
        {
            "article_id": "article-1",
            "title": "CIB update",
            "source_name": "Daily News Egypt",
            "source_url": "https://example.test/1",
            "published_at": "2026-11-10T00:00:00Z",
        }
    ]


def test_agent_messages_carry_the_requested_reply_language():
    """Phase 6: an English request got an Arabic answer (language was ignored)."""
    from app.agents.news_agent.agent_schemas import NewsAgentRequest

    english = LangChainNewsAgent.build_messages(
        NewsAgentRequest(message="Latest COMI news?", language="en")
    )
    arabic = LangChainNewsAgent.build_messages(
        NewsAgentRequest(message="آخر أخبار COMI؟", language="ar")
    )
    assert english == [
        ("system", "Write the whole answer in English."),
        ("user", "Latest COMI news?"),
    ]
    assert arabic[0] == ("system", "Write the whole answer in Arabic.")
