"""Sound explanations must reach the user; unsupported ones must not.

The sample sentences come from real gpt-oss-120b drafts that were rejected.
"""

from __future__ import annotations

import json
from datetime import date

import pytest

from app.explanation.adapters import adapt_recommendation
from app.explanation.constants import ARABIC_RISK_DISCLAIMER
from app.explanation.evidence import NewsEvidenceRetriever
from app.explanation.generator import ExplanationDraft, ExplanationGenerator
from app.explanation.graph import ExplanationGraph
from app.explanation.llm import StructuredLLMError
from app.explanation.schemas import (
    DataAvailability,
    EvidenceItem,
    EvidenceResult,
    ExplanationLanguage,
    ExplanationMode,
    RecommendationExplanationRequest,
)
from app.explanation.validator import (
    _closest_recorded,
    _sentences,
    remove_unsupported_sentences,
    find_advisory_language,
    validate_prepared_explanation_draft,
)
from app.investor.checkpointer import create_memory_checkpointer
from app.recommendation.schemas import (
    ConfidenceLevel,
    RecommendationDataQuality,
    RecommendationDecision as D,
    RecommendationResult,
)

INDICATORS = {
    "close": 46.8,
    "rsi14": 42.31,
    "adx14": 17.53456569771198,
    "macd": -3.4518923888491884,
    "atr_pct": 3.6385682641038364,
    "percentile": 90.07936507936508,
}


def _draft(explanation: str, *, summary: str = "ملخص النتيجة.", **fields) -> ExplanationDraft:
    return ExplanationDraft(
        summary=summary, explanation=explanation, disclaimer=ARABIC_RISK_DISCLAIMER, **fields
    )


def _errors(text: str, decision: D = D.AVOID, indicators: dict | None = None) -> list[str]:
    return validate_prepared_explanation_draft(
        _draft(text, decision=decision),
        mode=ExplanationMode.RECOMMENDATION,
        language=ExplanationLanguage.ARABIC,
        input_payload={"indicators": indicators or INDICATORS},
        evidence=EvidenceResult(status=DataAvailability.NOT_FOUND),
        expected_decision=decision,
    )


@pytest.mark.parametrize(
    "text",
    [
        "The MACD is \u20113.45, which is weak.",  # non-breaking hyphen as a minus sign
        "The MACD is \u22123.45, which is weak.",
        "ATR is 3.638%.",  # cut short, not rounded
        "Volatility sits at percentile ≈ 90.",
        "RSI is around 42.",
        "مؤشر RSI حوالي 42.",
        "ADX and RSI are about 18 and 42.",
        "Momentum fell 3.45 over the period.",
        "Data is current up to 2026\u201112\u201103.",
        "1. The close is 46.80.\n2. RSI is 42.31.",
    ],
)
def test_true_numbers_pass_however_the_model_writes_them(text: str) -> None:
    assert _errors(text) == []


@pytest.mark.parametrize(
    "text",
    [
        "RSI is 42.",  # silently rounded
        "RSI is around 45.",
        "RSI is below the neutral level of 50.",
        "MACD is 3.45.",  # lost its minus sign
        "ATR is 3.62%.",
        "Support is only 0.15 away.",  # worked out by the model
    ],
)
def test_wrong_or_invented_numbers_are_still_rejected(text: str) -> None:
    assert _errors(text) == ["unsupported_numeric_claim"]


@pytest.mark.parametrize("decision", [D.AVOID, D.WATCH, D.NO_RECOMMENDATION])
@pytest.mark.parametrize(
    "text",
    [
        "الشروط الحالية لا تدعم الشراء.",
        "ولا توجد إشارة شراء واضحة.",
        "وعدم اتخاذ خطوة شراء حالًا.",
        "المؤشر في منطقة ذروة البيع.",
        "السعر قد يكون مفرط البيع.",
        "السعر ليس في حالة تشبع شراء أو بيع.",
        "المؤشرات لا تُظهر إشارة واضحة للشراء أو البيع.",
        "نظراً لعدم وجود إشارات واضحة للشراء أو البيع.",
        "There is no clear buy or sell signal.",
        "The setup does not support buying right now.",
        "Conditions don’t support buying.",
        "Support has not held recently.",
        "The stock sold off last week.",
    ],
)
def test_wording_that_agrees_with_the_decision_passes(text: str, decision: D) -> None:
    assert find_advisory_language(text, allowed_decision=decision) == []


@pytest.mark.parametrize("decision", [D.AVOID, D.WATCH, D.NO_RECOMMENDATION])
@pytest.mark.parametrize(
    "text",
    [
        "You should buy now.",
        "Do not hesitate to buy.",
        "There is no reason not to buy.",
        "There is no reason to avoid buying; buy today.",
        "It is not too late to buy.",
        "لا تتردد في الشراء.",
        "لا توجد أسباب تمنع الشراء.",
        "لا يوجد سبب لعدم الشراء.",
        "لا تفوت فرصة الشراء.",
        "بع السهم.",
        "Keep holding the stock.",
        "The stock should be sold off.",
    ],
)
def test_contradicting_advice_is_still_caught(text: str, decision: D) -> None:
    assert find_advisory_language(text, allowed_decision=decision)


def test_direct_do_not_buy_is_only_for_avoid() -> None:
    assert find_advisory_language("أقترح عدم اتخاذ أي إجراء شراء.", allowed_decision=D.AVOID) == []
    assert find_advisory_language("Stay away from buying it.", allowed_decision=D.AVOID) == []
    assert find_advisory_language("Do not buy it.", allowed_decision=D.AVOID) == []
    assert find_advisory_language("Do not buy it.", allowed_decision=D.WATCH)


def test_alerts_stay_strict() -> None:
    assert find_advisory_language("There is no buy signal.")
    assert find_advisory_language("الشروط لا تدعم الشراء.")


def test_sentence_split_loses_nothing() -> None:
    text = "مقدمة: 46.8.\n\n- **RSI** عند 42.31. ضعيف؟ نعم!\n2. Second point; more. "
    assert "".join(m + "".join(parts) for m, parts in _sentences(text)) == text


def test_a_correction_never_suggests_an_unrelated_number() -> None:
    assert _closest_recorded("42", {"42.31", "17.5"}) == "42.31"
    assert _closest_recorded("1", {"0.6", "42.31"}) is None
    assert _closest_recorded("50", {"49.598"}) == "49.6"
    assert _closest_recorded("70", {"42.31"}) is None


# --- Retry and repair inside the graph --------------------------------------

GOOD = "الاتجاه العام للسهم ضعيف وسعر الإغلاق المسجل هو 46.8 جنيه."
MORE = "مؤشر RSI عند 42.31 ويعكس زخمًا محدودًا في الحركة الأخيرة."
BAD = "المستوى المحايد هو 50."


class _LLM:
    def __init__(self, *outputs) -> None:
        self.outputs = list(outputs)
        self.calls: list[dict] = []

    async def generate_structured(self, **kwargs):
        self.calls.append(kwargs)
        output = self.outputs.pop(0)
        if isinstance(output, Exception):
            raise output
        return output


class _NoNews:
    async def retrieve(self, query):
        return EvidenceResult(status=DataAvailability.NOT_FOUND)


async def _explain(llm: _LLM, *, checkpointer=None, thread_id: str | None = None):
    recommendation = RecommendationResult(
        ticker="COMI.CA",
        trading_date=date(2026, 12, 3),
        config_version="recommendation-v2",
        decision=D.AVOID,
        confidence=ConfidenceLevel.LOW,
        indicators=INDICATORS,
        data_quality=RecommendationDataQuality(
            price_status="valid", last_price_date=date(2026, 12, 3)
        ),
    )
    graph = ExplanationGraph(
        generator=ExplanationGenerator(llm),
        retriever=NewsEvidenceRetriever(_NoNews()),
        checkpointer=checkpointer,
    )
    return await graph.ainvoke(
        adapted=adapt_recommendation(
            RecommendationExplanationRequest(recommendation=recommendation)
        ),
        user_id="user-1",
        thread_id=thread_id,
        expected_decision=D.AVOID,
    )


@pytest.mark.asyncio
async def test_retry_names_the_exact_number_and_sends_the_draft_back() -> None:
    llm = _LLM(_draft(f"{GOOD} RSI is 42."), _draft(f"{GOOD} {MORE}"))
    response = await _explain(llm)

    assert response.failure_reason is None
    request = json.loads(llm.calls[1]["user_prompt"])
    assert request["corrections"] == [
        'Write the recorded value 42.31 instead of "42" in: RSI is 42.'
    ]
    assert request["previous_draft"]["explanation"].startswith(GOOD)
    assert "corrections" not in json.loads(llm.calls[0]["user_prompt"])


@pytest.mark.asyncio
async def test_only_the_bad_sentence_is_removed_after_a_second_failure() -> None:
    bad = _draft(f"{GOOD} {BAD} {MORE}", summary="المستوى 70 مرتفع.", facts=["RSI: 42.31", "Limit: 70"])
    response = await _explain(_LLM(bad, bad))

    assert response.failure_reason is None
    assert response.status != "unavailable"
    assert response.explanation == f"{GOOD} {MORE}"
    assert response.summary == GOOD
    assert response.facts == ["RSI: 42.31"]


@pytest.mark.asyncio
async def test_a_rate_limited_retry_keeps_the_first_drafts_sound_sentences() -> None:
    llm = _LLM(_draft(f"{GOOD} {BAD} {MORE}"), StructuredLLMError("HTTP 429"))
    response = await _explain(llm)

    assert response.failure_reason is None
    assert response.explanation == f"{GOOD} {MORE}"


@pytest.mark.asyncio
async def test_a_mostly_unsupported_draft_still_uses_the_safe_fallback() -> None:
    bad = _draft("المستوى المحايد هو 50. يجب أن تبيع السهم فورًا لأن الحد هو 70. ضعيف.")
    response = await _explain(_LLM(bad, bad))

    assert response.failure_reason == "ungrounded_explanation"
    assert "70" not in response.explanation


@pytest.mark.asyncio
async def test_rejected_text_is_not_kept_in_the_saved_thread() -> None:
    checkpointer = create_memory_checkpointer()
    await _explain(
        _LLM(_draft(f"{GOOD} {BAD} {MORE}"), StructuredLLMError("HTTP 429")),
        checkpointer=checkpointer,
        thread_id="t1",
    )
    latest = [item async for item in checkpointer.alist(None)][0]
    assert latest.checkpoint["channel_values"]["rejected_drafts"] == []


# --- Company names ----------------------------------------------------------


@pytest.mark.parametrize("decision", [None, D.AVOID, D.WATCH, D.BUY])
@pytest.mark.parametrize(
    "text",
    [
        "EFG Holding closed higher.",
        "EFG Holding's revenue rose.",
        "سهم EFG Holding تحت المتابعة.",
        "Beltone Holding, Raya Holding and Qalaa Holdings were active.",
        "TMG Holding announced a project.",
    ],
)
def test_a_holding_company_name_is_not_advice(text: str, decision: D | None) -> None:
    assert find_advisory_language(text, allowed_decision=decision) == []


@pytest.mark.parametrize(
    "text",
    [
        "Keep holding EFG Holding.",
        "We suggest holding the stock.",
        "EFG Holding is worth holding.",
        "Sell EFG Holding.",
        "Hold EFG Holding.",
        "Arabia Investments Holding rose.",  # not in the catalog or the supplied news
    ],
)
def test_advice_about_a_holding_company_is_still_caught(text: str) -> None:
    assert find_advisory_language(text, allowed_decision=D.WATCH)


def _news(title: str) -> EvidenceResult:
    return EvidenceResult(
        status=DataAvailability.AVAILABLE, items=[EvidenceItem(evidence_id="a1", title=title)]
    )


def _news_errors(text: str, title: str) -> list[str]:
    return validate_prepared_explanation_draft(
        _draft(text, decision=D.WATCH),
        mode=ExplanationMode.RECOMMENDATION,
        language=ExplanationLanguage.ARABIC,
        input_payload={"indicators": INDICATORS},
        evidence=_news(title),
        expected_decision=D.WATCH,
    )


def test_a_holding_company_named_in_the_news_may_be_repeated() -> None:
    title = "Arabia Investments Holding invites its stakeholders"
    assert _news_errors("Arabia Investments Holding called a meeting.", title) == []
    assert _news_errors("Arabia Investments Holding is worth holding.", title)
    # A headline cannot smuggle advice in as a name.
    assert _news_errors("Keep Holding the stock.", "Analysts say Keep Holding the stock")


# --- Wording left behind by a removed sentence ------------------------------


def _repaired(text: str) -> str:
    result = remove_unsupported_sentences(
        _draft(text, decision=D.AVOID),
        mode=ExplanationMode.RECOMMENDATION,
        input_payload={"indicators": INDICATORS},
        evidence=EvidenceResult(status=DataAvailability.NOT_FOUND),
        expected_decision=D.AVOID,
    )
    assert result is not None
    return result.explanation


@pytest.mark.parametrize(
    ("after", "expected"),
    [
        # Refers to what was removed, so it goes too.
        ("رغم هذه الأخبار الإيجابية، فهي لا تغير الإشارات الفنية.", ""),
        ("وهذا يعني أن الزخم ضعيف.", ""),
        ("Despite this positive news, the signals are unchanged.", ""),
        ("This suggests weak momentum.", ""),
        ("The engine still outweighs this news.", ""),
        # Only the linking words go.
        ("لذلك، من الأفضل متابعة السهم.", " من الأفضل متابعة السهم."),
        ("بالإضافة إلى ذلك، التقلب مرتفع.", " التقلب مرتفع."),
        ("However, the trend is weak.", " The trend is weak."),
        # Stands on its own already.
        ("هذا السهم تحت المتابعة.", " هذا السهم تحت المتابعة."),
        ("These indicators are weak.", " These indicators are weak."),
        ("Both the trend and momentum are weak.", " Both the trend and momentum are weak."),
    ],
)
def test_wording_that_hung_on_a_removed_sentence_is_tidied(after: str, expected: str) -> None:
    assert _repaired(f"{GOOD} {MORE} {BAD} {after}") == f"{GOOD} {MORE}{expected}"


def test_references_stay_when_what_they_refer_to_stays() -> None:
    text = f"{GOOD} أعلنت الشركة خبرًا عن توسعها، وهو خبر جيد. رغم هذه الأخبار الإيجابية، الاتجاه ضعيف."
    assert _repaired(f"{text} {BAD}") == text


def test_an_introduction_goes_with_its_whole_list_only() -> None:
    head = f"{GOOD} {MORE}"
    assert _repaired(f"{head}\n**المستويات**:\n- {BAD}\n- الحد هو 70.\n\nالاتجاه ضعيف.") == (
        f"{head}\n\nالاتجاه ضعيف."
    )
    assert _repaired(f"{head}\nالمستويات:\n- {BAD}\n- الزخم ضعيف.") == (
        f"{head}\nالمستويات:\n- الزخم ضعيف."
    )


def test_tidying_never_costs_the_reader_the_explanation() -> None:
    long = "وهذا يعني أن الزخم ضعيف وأن الاتجاه العام للسهم ما زال هابطًا في الفترة الأخيرة دون تغيير."
    assert _repaired(f"{BAD} {long}") == long
