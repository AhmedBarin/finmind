"""Phase 6 regressions for the news routes and text search."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete

from app.auth.models import User
from app.companies.models import Company
from app.core.dependencies import get_news_analysis_service
from app.core.security import create_access_token, hash_password
from app.db.session import SessionLocal, engine
from app.main import app
from app.news.models import ArticleCompanyLink, NewsArticle, NewsSource
from app.news.tool_repository import NewsToolRepository

pytestmark = pytest.mark.asyncio(loop_scope="module")


@pytest_asyncio.fixture(scope="module", loop_scope="module", autouse=True)
async def dispose_engine_after_module():
    await engine.dispose()
    yield
    await engine.dispose()


def _client() -> AsyncClient:
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def _user(role: str = "investor") -> tuple[User, dict[str, str]]:
    async with SessionLocal() as session:
        user = User(
            email=f"news_{uuid4().hex[:8]}@finmind-test.com",
            hashed_password=hash_password("StrongPassword123!"),
            role=role,
        )
        session.add(user)
        await session.commit()
        await session.refresh(user)
    token = create_access_token({"sub": str(user.id)})
    return user, {"Authorization": f"Bearer {token}"}


async def _articles(token: str, count: int, companies: int = 2):
    """``count`` articles whose titles contain ``token``, each linked to every company."""
    async with SessionLocal() as session:
        source = NewsSource(
            source_key=f"p6-{token}",
            name="Phase 6 Source",
            base_url="https://p6.example.test",
            content_policy="full_text",
            enabled=True,
        )
        firms = [
            Company(ticker=f"Q{token[:6]}{i}".upper(), name_en=f"Phase6 {token} {i}")
            for i in range(companies)
        ]
        session.add_all([source, *firms])
        await session.flush()
        now = datetime.now(UTC)
        articles = []
        # Oldest first, so an unordered read returns the oldest articles.
        for index in range(count):
            article = NewsArticle(
                source_id=source.id,
                source_url=f"https://p6.example.test/{token}/{index}",
                title_original=f"{token} dividend {index}",
                title_normalized=f"{token} dividend {index}",
                language="en",
                published_at=now - timedelta(hours=count - index),
                content_rights="full_text",
                processing_status="pending",
            )
            session.add(article)
            articles.append(article)
        await session.flush()
        for article in articles:
            for firm in firms:
                session.add(
                    ArticleCompanyLink(
                        article_id=article.id,
                        company_id=firm.id,
                        ticker_at_analysis=firm.ticker,
                        link_method="ticker_match",
                        link_status="confirmed",
                        link_confidence=1.0,
                        relevance_score=1.0,
                    )
                )
        await session.commit()
        return [a.id for a in articles], [f.ticker for f in firms]


async def test_deleted_account_token_is_rejected_by_news_routes() -> None:
    user, headers = await _user()
    async with SessionLocal() as session:
        await session.execute(delete(User).where(User.id == user.id))
        await session.commit()
    async with _client() as client:
        resp = await client.post(
            "/news/recent", json={"tickers": ["COMI"]}, headers=headers
        )
    assert resp.status_code == 401


async def test_only_admins_or_the_service_token_can_run_groq_analysis() -> None:
    _investor, investor = await _user()
    _admin, admin = await _user("admin")

    class Missing:
        async def analyze_article(self, session, *, article_id, company_id=None):
            raise LookupError("News article not found")

    app.dependency_overrides[get_news_analysis_service] = Missing
    try:
        async with _client() as client:
            article = f"/news/articles/{uuid4()}/analysis"
            analyze = {"permitted_text": "text"}
            assert (await client.post(article, headers=investor)).status_code == 403
            assert (
                await client.post("/news/analyze", json=analyze, headers=investor)
            ).status_code == 403
            assert (await client.post(article, headers=admin)).status_code == 404
    finally:
        app.dependency_overrides.pop(get_news_analysis_service, None)


async def test_company_news_route_uses_the_path_ticker_without_a_body() -> None:
    token = uuid4().hex[:6]
    ids, tickers = await _articles(token, 1, companies=1)
    _user_row, headers = await _user()
    async with _client() as client:
        resp = await client.post(
            f"/news/companies/{tickers[0].lower()}.ca/news", headers=headers
        )
    assert resp.status_code == 200, resp.text
    assert [a["article_id"] for a in resp.json()["data"]["articles"]] == [str(ids[0])]


async def test_text_search_returns_the_newest_matches_with_all_their_companies() -> None:
    token = uuid4().hex[:6]
    ids, tickers = await _articles(token, 4)
    async with SessionLocal() as session:
        rows = await NewsToolRepository().list_articles(session, query=token, limit=2)
    assert [row.article.id for row in rows] == [ids[3], ids[2]]
    assert all(sorted(row.company_tickers) == sorted(tickers) for row in rows)


async def test_agent_analysis_tool_reads_stored_analyses_and_never_calls_groq() -> None:
    """Phase 6: the agent's tool ran Groq analysis for any signed-in user."""
    import inspect

    from app.agents.news_agent.analysis_tools import read_stored_analysis
    from app.agents.news_agent.tool_registry import build_news_tools
    from app.news.analysis_repository import NewsAnalysisRepository
    from app.news.analysis_schemas import StructuredNewsAnalysis

    assert "analysis_tools" not in inspect.signature(build_news_tools).parameters

    token = uuid4().hex[:6]
    (analysed, pending), _tickers = await _articles(token, 2, companies=1)
    async with SessionLocal() as session:
        await NewsAnalysisRepository().save_analysis(
            session,
            article_id=analysed,
            company_id=None,
            analysis=StructuredNewsAnalysis.model_validate(
                {
                    "event_type": "earnings_results",
                    "direction": "unknown",
                    "relevance_score": 0.9,
                    "novelty_score": 0.5,
                    "confidence": {
                        "event_type": 0.9, "direction": 0.8,
                        "relevance": 0.9, "novelty": 0.5,
                    },
                    "summary_ar": "نتائج أقوى.",
                    "evidence_spans": [],
                    "requires_human_review": True,
                    "limitations": [],
                }
            ),
            analysis_version="analysis-v1",
            prompt_version="p",
            taxonomy_version="t",
            pipeline_version="pl",
            model_provider="groq",
            model_name="m",
        )
        await session.commit()

    async with SessionLocal() as session:
        stored = await read_stored_analysis(session, analysed)
        missing = await read_stored_analysis(session, pending)
        unknown = await read_stored_analysis(session, uuid4())

    assert stored.status == "ok"
    assert stored.data.items[0].analysis.event_type == "earnings_results"
    assert missing.status == "not_analyzed"
    assert unknown.status == "not_found"
