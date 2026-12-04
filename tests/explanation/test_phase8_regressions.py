"""Phase 8 regressions: structured generation with Groq and Stock Q&A fallbacks."""

from __future__ import annotations

import json

import httpx
import pytest
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import BaseModel

from app.explanation.evidence import NewsEvidenceRetriever
from app.explanation.fallback import build_safe_stock_qa_fallback
from app.explanation.generator import ExplanationGenerator
from app.explanation.graph import ExplanationGraph
from app.explanation.llm import GroqStructuredLLMClient
from app.explanation.schemas import ExplanationLanguage, StockQARequest
from app.explanation.stock_qa import _ANSWER_SYSTEM, StockQAAgent
from app.explanation.tools import build_stock_qa_tools


class _Out(BaseModel):
    answer: str


@pytest.mark.asyncio
async def test_json_mode_request_always_mentions_json() -> None:
    """Groq answers HTTP 400 in json_object mode unless a message says "json".

    The Stock Q&A and explanation prompts don't, so every answer fell back.
    """
    seen: dict[str, object] = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen["body"] = body
        text = " ".join(m["content"] for m in body["messages"]).casefold()
        if body["response_format"] == {"type": "json_object"} and "json" not in text:
            return httpx.Response(400, json={"error": {"message": "'messages' must contain the word 'json'"}})
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"answer":"ok"}'}}]})

    client = GroqStructuredLLMClient(api_key="k", model="m", transport=httpx.MockTransport(handler))
    assert "json" not in _ANSWER_SYSTEM.casefold()
    result = await client.generate_structured(
        system_prompt=_ANSWER_SYSTEM, user_prompt="question", output_model=_Out
    )
    assert result.answer == "ok"


def test_fallback_says_when_a_stock_has_no_stored_data() -> None:
    request = StockQARequest(question="What is the state of SWDY?", tickers=["SWDY.CA"], language="en")
    draft = build_safe_stock_qa_fallback(
        request, {"get_snapshot_history": [{"status": "not_found", "payload": None}]}
    )
    assert draft.answer == "There is no stored technical data for SWDY.CA yet."

    arabic = StockQARequest(question="ما وضع السويدي؟", tickers=["SWDY.CA"])
    assert arabic.language is ExplanationLanguage.ARABIC
    draft = build_safe_stock_qa_fallback(
        arabic, {"get_snapshot_history": [{"status": "not_found", "payload": None}]}
    )
    assert "SWDY.CA" in draft.answer and "أعد صياغة" not in draft.answer


class _NoLLM:
    async def generate_structured(self, **_: object) -> object:
        raise AssertionError("not called")


def test_nested_graphs_do_not_inherit_the_chat_checkpointer() -> None:
    """Run inside the chat turn, a graph compiled with checkpointer=None
    inherits the chat's Postgres checkpointer and writes about ten
    unreachable rows per turn. These graphs must opt out with False."""
    agent = StockQAAgent(llm=_NoLLM(), tools=build_stock_qa_tools(session=None))  # type: ignore[arg-type]
    assert agent.graph.checkpointer is False

    graph = ExplanationGraph(
        generator=ExplanationGenerator(_NoLLM()),
        retriever=NewsEvidenceRetriever(None),
        checkpointer=InMemorySaver(),
    )
    assert graph._stateless_graph.checkpointer is False


# --- Drafts from a real model must be able to pass validation ---------------

from app.explanation.constants import ARABIC_RISK_DISCLAIMER, ENGLISH_RISK_DISCLAIMER
from app.explanation.context_builder import ExplanationContext
from app.explanation.generator import ExplanationDraft
from app.explanation.schemas import DataAvailability, EvidenceResult, ExplanationMode
from app.explanation.validator import (
    StockQADraft,
    _claims_supported,
    validate_prepared_explanation_draft,
)


def test_rounded_numbers_count_as_grounded_but_new_numbers_do_not() -> None:
    """A stored RSI of 49.59836 written as "49.60" was an "unsupported number",
    so no real model answer could ever pass."""
    source = {"49.59836041022832", "126", "31.46"}
    assert _claims_supported({"49.6"}, source)  # "49.60" normalises to 49.6
    assert _claims_supported({"49.598", "126", "31.5"}, source)
    assert not _claims_supported({"49.7"}, source)
    assert not _claims_supported({"50"}, source)  # whole numbers must match exactly
    assert not _claims_supported({"70"}, source)


def test_follow_up_on_a_recommendation_may_name_its_recorded_decision() -> None:
    def errors(subject: dict) -> list[str]:
        draft = ExplanationDraft(
            summary="The recorded result is AVOID.",
            explanation="The system recorded AVOID because trend and momentum failed.",
            disclaimer=ENGLISH_RISK_DISCLAIMER,
        )
        return validate_prepared_explanation_draft(
            draft,
            mode=ExplanationMode.FOLLOW_UP,
            language=ExplanationLanguage.ENGLISH,
            input_payload={"prior_context": {"authorized_subject": subject}},
            evidence=EvidenceResult(status=DataAvailability.NOT_FOUND),
        )

    assert errors({"subject_type": "recommendation", "decision": "AVOID"}) == []
    assert errors({"subject_type": "recommendation", "decision": "BUY"}) == ["recommendation_language"]
    assert errors({"subject_type": "alert"}) == ["recommendation_language"]


class _Capture:
    def __init__(self, result: object) -> None:
        self.result = result
        self.user_prompts: list[str] = []

    async def generate_structured(self, *, system_prompt: str, user_prompt: str, output_model, **_: object):
        self.user_prompts.append(user_prompt)
        return self.result


@pytest.mark.asyncio
async def test_stock_qa_prompt_carries_the_language_and_the_disclaimer_is_ours() -> None:
    """The answer prompt said "Arabic unless the request asks for English" but
    never sent the language, so English questions got Arabic answers; and a
    paraphrased disclaimer failed validation although the response always
    carries the fixed text."""
    llm = _Capture(StockQADraft(answer="RSI14 is 49.6.", disclaimer="Not advice."))
    agent = StockQAAgent(llm=llm, tools=build_stock_qa_tools(session=None))  # type: ignore[arg-type]
    request = StockQARequest(question="What is COMI's RSI?", tickers=["COMI.CA"])
    draft = await agent._generate_draft(request, {}, strict=False)
    assert json.loads(llm.user_prompts[0])["language"] == "en"
    assert draft.disclaimer == ENGLISH_RISK_DISCLAIMER


@pytest.mark.asyncio
async def test_explanation_generator_sets_the_required_disclaimer() -> None:
    llm = _Capture(ExplanationDraft(summary="s", explanation="e", disclaimer="paraphrase"))
    draft = await ExplanationGenerator(llm).generate(  # type: ignore[arg-type]
        context=ExplanationContext(system_instructions="x", user_payload="{}", evidence_payload="[]"),
        mode=ExplanationMode.ALERT,
        language=ExplanationLanguage.ARABIC,
        expected_decision=None,
    )
    assert draft.disclaimer == ARABIC_RISK_DISCLAIMER


def test_glossary_definition_counts_when_the_label_is_spelled_out() -> None:
    """A correct answer labelled "RSI (14) value" was rejected as missing the
    requested RSI14 definition, so "What is COMI's RSI?" always fell back."""
    from app.explanation.glossary import get_indicator_glossary
    from app.explanation.schemas import StockQAFact
    from app.explanation.validator import validate_stock_qa_draft

    definition = get_indicator_glossary("RSI14").explanation_en
    tools = {
        "get_indicator_glossary": [{
            "status": "available",
            "definition": get_indicator_glossary("RSI14").model_dump(mode="json"),
        }],
        "get_snapshot_history": [{
            "status": "available", "data_date": "2026-12-03", "freshness_status": "fresh",
            "payload": {"snapshots": [{"ticker": "COMI.CA", "indicators": {"RSI14": 49.59836041022832}}]},
        }],
    }
    draft = StockQADraft(
        answer="On 2026-12-03 the RSI14 for COMI.CA was 49.60.",
        facts=[
            StockQAFact(label="RSI (14) value", value="49.60", source_tool="get_snapshot_history"),
            StockQAFact(label="RSI definition", value=definition, source_tool="get_indicator_glossary"),
        ],
        disclaimer=ENGLISH_RISK_DISCLAIMER,
    )
    request = StockQARequest(question="What is COMI's RSI?", tickers=["COMI.CA"])
    assert validate_stock_qa_draft(draft, request=request, tool_results=tools) == []
