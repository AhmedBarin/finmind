"""Phase 8 regressions: unified chat history, alerts, errors, glossary, tickers."""

from __future__ import annotations

from uuid import uuid4

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from app.orchestration import service as service_module
from app.orchestration.schemas import ChatRequest, RoutingPlan
from app.orchestration.service import UnifiedCopilotService
from app.orchestration.ticker_resolver import TickerResolver


class _DownLLM:
    """A provider outage: the router uses its deterministic path."""

    async def generate_structured(self, **_: object) -> object:
        raise RuntimeError("provider down")


class _QueueLLM:
    def __init__(self, responses: list[object]) -> None:
        self._responses = list(responses)

    async def generate_structured(self, **_: object) -> object:
        return self._responses.pop(0)


class _RecordingSession:
    """Records alert queries; there are no alerts."""

    def __init__(self) -> None:
        self.statements: list[object] = []

    async def scalar(self, statement: object) -> None:
        self.statements.append(statement)


@pytest.mark.asyncio
async def test_history_reads_the_thread_the_checkpointer_saved() -> None:
    """History looked under checkpoint_ns "orchestrator-v1" while LangGraph saves
    the root graph under "", so every thread returned 404 and the Assistant
    page dropped the conversation on reload."""
    service = UnifiedCopilotService(checkpointer=InMemorySaver(), llm=_DownLLM())
    user_id = uuid4()
    first = await service.chat(ChatRequest(message="hello"), user_id=user_id, session=None)  # type: ignore[arg-type]
    await service.chat(
        ChatRequest(message="hi again", thread_id=first.thread_id), user_id=user_id, session=None  # type: ignore[arg-type]
    )

    turns = await service.history(user_id=user_id, thread_id=first.thread_id)
    assert [t.role for t in turns] == ["user", "assistant", "user", "assistant"]
    assert turns[2].message == "hi again"
    # Another account never sees it.
    assert await service.history(user_id=uuid4(), thread_id=first.thread_id) == []


@pytest.mark.asyncio
async def test_invalid_alert_id_hint_is_rejected_without_a_query_or_memory() -> None:
    """A non-UUID alert_id reached SQL (DBAPIError shown to the user) and was
    remembered, so every later alert question in the thread failed too."""
    service = UnifiedCopilotService(llm=_DownLLM())
    session = _RecordingSession()
    user_id = uuid4()
    res = await service.chat(
        ChatRequest(message="explain my alert", context_hint={"alert_id": "not-a-uuid"}),
        user_id=user_id,
        session=session,  # type: ignore[arg-type]
    )
    assert res.intents == ["alert_explain"]
    assert res.reply == "That alert was not found in your account."
    assert "Error" not in res.reply
    assert session.statements == []
    state = service._memory[f"chat:{user_id}:{res.thread_id}"]
    assert state.get("last_alert_id") is None


@pytest.mark.asyncio
async def test_missing_requested_alert_is_not_swapped_for_the_latest() -> None:
    service = UnifiedCopilotService(llm=_DownLLM())
    session = _RecordingSession()
    res = await service.chat(
        ChatRequest(message="explain my alert", context_hint={"alert_id": str(uuid4())}),
        user_id=uuid4(),
        session=session,  # type: ignore[arg-type]
    )
    assert len(session.statements) == 1  # the named alert only, no "latest" lookup
    assert res.limitations == ["That alert was not found in your account."]


@pytest.mark.asyncio
async def test_failures_show_a_plain_message_not_the_exception_name(monkeypatch) -> None:
    async def boom(*_: object, **__: object) -> None:
        raise RuntimeError("db exploded")

    monkeypatch.setattr(service_module, "load_recommendation_inputs", boom)
    service = UnifiedCopilotService(llm=_DownLLM())
    res = await service.chat(
        ChatRequest(message="هل أشتري COMI؟"), user_id=uuid4(), session=None  # type: ignore[arg-type]
    )
    assert res.intents == ["recommendation"]
    assert res.limitations == ["تعذر تقييم السهم حالياً."]
    assert "RuntimeError" not in res.reply and "exploded" not in res.reply


@pytest.mark.asyncio
async def test_glossary_reply_lists_each_definition_once() -> None:
    """"What is RSI?" gave RSI14 (from the text) and RSI (from the model): the
    same definition twice."""
    llm = _QueueLLM(
        [RoutingPlan(intents=["glossary"], rewritten_question="What is RSI?", target_indicators=["RSI"])]
    )
    service = UnifiedCopilotService(llm=llm)
    res = await service.chat(ChatRequest(message="What is RSI?"), user_id=uuid4(), session=None)  # type: ignore[arg-type]
    assert res.intents == ["glossary"]
    assert res.reply.count("RSI14:") == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("text", "active", "expected"),
    [
        ("What do we know about the market today?", None, []),
        ("How are stocks in the Middle East doing?", None, []),
        ("How is WE doing?", None, ["ETEL"]),
        ("EAST news", None, ["EAST"]),
        ("comi rsi", None, ["COMI"]),
        # "ايه هو مؤشر الماكد بشكل عام؟" = "what is MACD in general?": no stock.
        ("ايه هو مؤشر الماكد بشكل عام؟", ["SWDY"], []),
        ("اشرحلي ده", ["COMI"], ["COMI"]),
    ],
)
async def test_resolver_ignores_common_words_and_whole_word_pronouns(text, active, expected) -> None:
    assert await TickerResolver().resolve(None, text, active_tickers=active) == expected


class _FollowUpExplainer:
    def __init__(self) -> None:
        self.requests: list[object] = []

    async def explain_follow_up(self, request, *, user_id, session):
        self.requests.append(request)

        class _Result:
            def model_dump(self, mode: str = "json") -> dict[str, str]:
                return {"explanation": "Grounded follow-up from the stored recommendation."}

        return _Result()


@pytest.mark.asyncio
async def test_recommendation_follow_up_reaches_the_explanation_service() -> None:
    """FollowUpRequest was built with thread_id=None, which it rejects, so the
    chat always fell back for recommendation follow-ups."""
    explainer = _FollowUpExplainer()
    llm = _QueueLLM(
        [RoutingPlan(intents=["follow_up"], rewritten_question="Explain the COMI result more", resolved_tickers=["COMI"])]
    )
    service = UnifiedCopilotService(llm=llm, explanation_service=explainer)  # type: ignore[arg-type]
    user_id = uuid4()
    rec_id = str(uuid4())
    service._memory[f"chat:{user_id}:t1"] = {
        "turns": [{"role": "user", "message": "Should I buy COMI?"}, {"role": "assistant", "message": "AVOID"}],
        "active_tickers": ["COMI"],
        "last_mode": "recommendation",
        "response": {"reply": "AVOID", "recommendation": {"id": rec_id, "ticker": "COMI.CA", "decision": "AVOID"}},
    }
    res = await service.chat(
        ChatRequest(message="explain more", thread_id="t1"), user_id=user_id, session=None  # type: ignore[arg-type]
    )
    assert len(explainer.requests) == 1
    assert res.reply == "Grounded follow-up from the stored recommendation."


@pytest.mark.asyncio
async def test_alert_questions_never_ask_which_alert() -> None:
    """The model routed "اشرحلي التنبيه ده" to alert_explain but asked for
    clarification; with the alert id in the hint the chat replied
    "which alert do you mean?" instead of explaining it."""
    asks = RoutingPlan(
        intents=["alert_explain"], rewritten_question="Explain this alert", language="ar",
        needs_clarification=True, clarification_question="من فضلك وضح أي تنبيه تقصد؟",
    )
    for hint in ({"alert_id": str(uuid4())}, None):
        service = UnifiedCopilotService(llm=_QueueLLM([asks]))
        res = await service.chat(
            ChatRequest(message="اشرحلي التنبيه ده", context_hint=hint),
            user_id=uuid4(),
            session=_RecordingSession(),  # type: ignore[arg-type]
        )
        assert res.intents == ["alert_explain"]
        assert "وضح" not in res.reply
