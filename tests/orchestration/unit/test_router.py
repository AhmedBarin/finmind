from datetime import UTC, date, datetime
from uuid import uuid4

import pytest

from app.explanation.schemas import ExplanationLanguage, StockQARequest
from app.explanation.stock_qa import _preferred_stock_qa_calls
from app.orchestration.router_llm import SemanticRouter
from app.orchestration.schemas import ChatRequest, RoutingPlan
from app.orchestration.service import (
    GroundedFollowUpAnswer,
    UnifiedCopilotService,
    _filter_news_citations,
)
from app.orchestration.ticker_resolver import (
    TickerResolver,
    canonicalize_ticker,
    to_base_ticker,
    to_market_ticker,
)


class _FakeLLM:
    def __init__(self, responses: list[object]) -> None:
        self._responses = list(responses)

    async def generate_structured(self, *, system_prompt: str, user_prompt: str, output_model):
        return self._responses.pop(0)


@pytest.mark.asyncio
async def test_arabic_recommendation_routes_with_simpler_style() -> None:
    plan = await SemanticRouter().route(
        message="هل أشتري التجاري الدولي؟ اشرحلي بشكل مبسط",
        memory={},
        candidates=["COMI"],
    )
    assert plan.intents == ["recommendation"]
    assert plan.resolved_tickers == ["COMI"]
    assert plan.style_hint == "simpler"
    assert plan.language == "ar"


@pytest.mark.asyncio
async def test_follow_up_uses_previous_mode() -> None:
    plan = await SemanticRouter().route(
        message="اشرحلي أكتر",
        memory={"last_intents": ["stock_qa"]},
        candidates=["COMI"],
    )
    assert plan.intents == ["follow_up"]
    assert plan.style_hint == "more_detailed"


@pytest.mark.asyncio
async def test_news_without_ticker_requests_clarification() -> None:
    plan = await SemanticRouter().route(
        message="ما آخر الأخبار؟",
        memory={},
        candidates=[],
    )
    assert plan.intents == ["news"]
    assert plan.needs_clarification is True


@pytest.mark.asyncio
async def test_general_arabic_glossary_does_not_require_a_ticker() -> None:
    plan = await SemanticRouter().route(
        message="ما معنى الزخم والمقاومة والدعم؟",
        memory={},
        candidates=[],
    )
    assert plan.intents == ["glossary"]
    assert plan.needs_clarification is False


@pytest.mark.asyncio
async def test_profile_help_is_not_routed_to_generic_help() -> None:
    plan = await SemanticRouter().route(
        message="How does my investor profile affect recommendations?",
        memory={},
        candidates=[],
    )
    assert plan.intents == ["profile_help"]
    assert plan.needs_clarification is False


@pytest.mark.asyncio
async def test_ticker_resolver_handles_arabic_and_english_aliases_without_db() -> None:
    resolver = TickerResolver()
    assert await resolver.resolve(None, "هل أشتري البنك التجاري الدولي؟") == ["COMI"]
    assert await resolver.resolve(None, "إيه آخر أخبار TMG خلال آخر 30 يوم؟") == ["TMGH"]
    assert await resolver.resolve(None, "What is CIB's RSI?") == ["COMI"]
    assert await resolver.resolve(None, "إيه آخر أخبار جهينة؟") == ["JUFO"]
    assert canonicalize_ticker("CIB") == "COMI"
    assert canonicalize_ticker("TMG") == "TMGH"
    assert to_market_ticker("COMI") == "COMI.CA"
    assert to_base_ticker("COMI.CA") == "COMI"


@pytest.mark.asyncio
async def test_router_canonicalizes_llm_company_names_and_upgrades_stock_indicator_query() -> None:
    fake_llm = _FakeLLM(
        [
            RoutingPlan(
                intents=["recommendation"],
                rewritten_question="Should I buy CIB?",
                resolved_tickers=["CIB"],
                language="ar",
            ),
            RoutingPlan(
                intents=["glossary"],
                rewritten_question="What is COMI's RSI?",
                resolved_tickers=["COMI"],
                target_indicators=["RSI14"],
                language="en",
            ),
        ]
    )
    router = SemanticRouter(fake_llm)

    rec_plan = await router.route(message="هل أشتري البنك التجاري الدولي؟", memory={}, candidates=[])
    assert rec_plan.resolved_tickers == ["COMI"]
    assert rec_plan.intents == ["recommendation"]

    rsi_plan = await router.route(message="What is COMI's RSI?", memory={}, candidates=["COMI"])
    assert rsi_plan.intents == ["stock_qa"]
    assert rsi_plan.resolved_tickers == ["COMI"]


def test_stock_qa_what_is_ticker_rsi_fetches_snapshot_not_only_glossary() -> None:
    req = StockQARequest(
        question="What is COMI's RSI?",
        tickers=["COMI.CA"],
        language=ExplanationLanguage.ENGLISH,
    )
    calls = _preferred_stock_qa_calls(req, as_of_date=date(2026, 12, 4))
    assert calls is not None
    tool_names = [call.name for call in calls]
    assert "get_indicator_glossary" in tool_names
    assert "get_snapshot_history" in tool_names
    snap_call = next(c for c in calls if c.name == "get_snapshot_history")
    assert snap_call.arguments["ticker"] == "COMI.CA"


def test_filter_news_citations_removes_unrelated_articles() -> None:
    now = datetime(2026, 12, 4, tzinfo=UTC)
    payload = {
        "answer": (
            "• 1 ديسمبر 2026 — TMG to invest over $1bn in three-hotel tourism project in Cairo "
            "— [Daily News Egypt](https://dailynewsegypt.com/2026/12/02/tmg-hotels/)"
        ),
        "citations": [
            {
                "article_id": "1",
                "title": "TMG to invest over $1bn in three-hotel tourism project in Cairo - Dailynewsegypt",
                "source_url": "https://dailynewsegypt.com/2026/12/02/tmg-hotels/",
                "published_at": "2026-12-01T10:00:00Z",
            },
            {
                "article_id": "2",
                "title": "Egypt’s Real estate sales in 2020 will remain subdued: Pharos",
                "source_url": "https://dailynewsegypt.com/2020/05/01/old/",
                "published_at": "2020-05-01T10:00:00Z",
            },
            {
                "article_id": "3",
                "title": "SAP Egypt hosts its Sustainable Energy Forum",
                "source_url": "https://dailynewsegypt.com/2026/11/01/sap/",
                "published_at": "2026-11-01T10:00:00Z",
            },
        ],
    }
    filtered = _filter_news_citations(payload, question="إيه آخر أخبار TMG خلال آخر 30 يوم؟", now=now)
    assert [c["article_id"] for c in filtered["citations"]] == ["1"]


@pytest.mark.asyncio
async def test_follow_up_on_prior_news_and_indicator_coreference() -> None:
    fake_llm = _FakeLLM(
        [
            # Turn 1 router + grounded follow-up answer for "اشرحلي الخبر الأول بشكل مبسط"
            RoutingPlan(
                intents=["follow_up"],
                rewritten_question="اشرح الخبر الأول عن مشروع طلعت مصطفى السياحي بشكل مبسط",
                resolved_tickers=["TMGH"],
                style_hint="simpler",
                language="ar",
            ),
            GroundedFollowUpAnswer(
                answer="ببساطة: مجموعة طلعت مصطفى وقّعت اتفاقاً لاستثمار أكثر من مليار دولار لبناء 3 فنادق على النيل في القاهرة.",
                limitations=[],
            ),
            # Turn 2 router + grounded follow-up for "اشرحلي دي كانت إيه؟" referring to RSI14
            RoutingPlan(
                intents=["follow_up"],
                rewritten_question="اشرح معنى مؤشر RSI14 المذكور في الرسالة السابقة",
                resolved_tickers=["COMI"],
                target_indicators=["RSI14"],
                style_hint="simpler",
                language="ar",
            ),
            GroundedFollowUpAnswer(
                answer="مؤشر RSI14 يقيس قوة الزخم بين المكاسب والخسائر خلال آخر 14 جلسة على مقياس من 0 إلى 100.",
                limitations=[],
            ),
        ]
    )
    service = UnifiedCopilotService(llm=fake_llm)
    user_id = uuid4()
    thread_id = "thread-1"
    key = f"chat:{user_id}:{thread_id}"
    service._memory[key] = {
        "turns": [
            {"role": "user", "message": "إيه آخر أخبار TMG خلال آخر 30 يوم؟"},
            {"role": "assistant", "message": "أعلنت مجموعة طلعت مصطفى عن استثمار مليار دولار في 3 فنادق على النيل."},
        ],
        "active_tickers": ["TMGH"],
        "last_mode": "news",
        "last_mentioned_indicators": ["RSI14"],
        "response": {
            "reply": "أعلنت مجموعة طلعت مصطفى عن استثمار مليار دولار في 3 فنادق على النيل.",
            "resolved_tickers": ["TMGH"],
            "news": {
                "status": "ok",
                "answer": "أعلنت مجموعة طلعت مصطفى عن استثمار مليار دولار في 3 فنادق على النيل.",
                "citations": [{"article_id": "1", "title": "TMG Nile Hotels"}],
            },
        },
    }

    res1 = await service.chat(
        ChatRequest(message="اشرحلي الخبر الأول بشكل مبسط", thread_id=thread_id),
        user_id=user_id,
        session=None,  # type: ignore[arg-type]
    )
    assert res1.intents == ["follow_up"]
    assert "مليار دولار" in res1.reply
    assert "could not produce a grounded answer" not in res1.reply.lower()

    res2 = await service.chat(
        ChatRequest(message="اشرحلي دي كانت إيه؟", thread_id=thread_id),
        user_id=user_id,
        session=None,  # type: ignore[arg-type]
    )
    assert res2.intents == ["follow_up"]
    assert "RSI14" in res2.reply
    assert "could not produce a grounded answer" not in res2.reply.lower()
