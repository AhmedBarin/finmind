from __future__ import annotations

from app.explanation.constants import ARABIC_RISK_DISCLAIMER, ENGLISH_RISK_DISCLAIMER
from app.explanation.schemas import StockQAFact, StockQARequest
from app.explanation.validator import (
    StockQADraft,
    find_recommendation_language,
    validate_stock_qa_draft,
)


def _request(**overrides):
    values = {"question": "ما قيمة RSI؟", "tickers": ["COMI.CA"]}
    values.update(overrides)
    return StockQARequest(**values)


def _tools():
    return {
        "get_technical_snapshot": [
            {
                "status": "available",
                "data_date": "2026-11-24",
                "freshness_status": "fresh",
                "trading_days_old": 0,
                "payload": {"ticker": "COMI.CA", "indicators": {"rsi14": 54.2}},
            }
        ]
    }


def _valid_draft(**overrides):
    values = {
        "answer": "تُظهر البيانات المسجلة أن قراءة RSI هي 54.2.",
        "facts": [
            StockQAFact(
                label="RSI14",
                value="54.2",
                source_tool="get_technical_snapshot",
            )
        ],
        "limitations": [],
        "disclaimer": ARABIC_RISK_DISCLAIMER,
    }
    values.update(overrides)
    return StockQADraft(**values)


def test_grounded_arabic_numeric_claim_and_fact_pass() -> None:
    errors = validate_stock_qa_draft(
        _valid_draft(), request=_request(), tool_results=_tools()
    )

    assert errors == []


def test_unsupported_numeric_claim_fails() -> None:
    draft = _valid_draft(answer="قيمة RSI هي 55.2.")

    errors = validate_stock_qa_draft(draft, request=_request(), tool_results=_tools())

    assert "unsupported_numeric_claim" in errors


def test_arabic_digits_are_checked_against_tool_numbers() -> None:
    draft = _valid_draft(answer="قيمة RSI هي ٥٤٫٢.")

    errors = validate_stock_qa_draft(draft, request=_request(), tool_results=_tools())

    assert "unsupported_numeric_claim" not in errors


def test_date_components_are_not_mistaken_for_financial_numeric_claims() -> None:
    draft = _valid_draft(answer="تاريخ البيانات هو 2026-11-24، وقيمة RSI هي 54.2.")

    errors = validate_stock_qa_draft(draft, request=_request(), tool_results=_tools())

    assert errors == []


def test_missing_or_wrong_tool_citation_fails() -> None:
    fact = StockQAFact(label="RSI14", value="54.2", source_tool="get_price_history")
    draft = _valid_draft(facts=[fact])

    errors = validate_stock_qa_draft(draft, request=_request(), tool_results=_tools())

    assert "fact_source_tool_not_used" in errors
    assert "fact_not_grounded_in_source_tool" in errors


def test_missing_disclaimer_fails() -> None:
    draft = _valid_draft(disclaimer="شرح عام للبيانات.")

    errors = validate_stock_qa_draft(draft, request=_request(), tool_results=_tools())

    assert "required_disclaimer_missing" in errors


def test_recommendation_terms_are_blocked_without_substring_false_positive() -> None:
    assert find_recommendation_language("You should BUY this")
    assert find_recommendation_language("Buying shares is advised")
    assert find_recommendation_language("The stockholder should hold")
    assert find_recommendation_language("أنصح بشراء السهم")
    assert not find_recommendation_language("The buyer reviewed the data")
    assert not find_recommendation_language("المعلومات الوصفية متاحة")


def test_missing_data_date_or_freshness_is_explicitly_invalid() -> None:
    tools = {
        "get_price_history": [
            {"status": "available", "data_date": None, "payload": {"close": 12}}
        ]
    }

    errors = validate_stock_qa_draft(
        _valid_draft(), request=_request(), tool_results=tools
    )

    assert "data_date_missing" in errors
    assert "freshness_missing" in errors


def test_combined_definition_and_relevance_question_requires_all_grounding() -> None:
    request = StockQARequest(
        question="Are RSI and momentum important here?",
        tickers=["COMI"],
        language="en",
    )
    tools = {
        "get_indicator_glossary": [
            {"definition": {"name": "RSI14"}},
            {"definition": {"name": "Momentum"}},
        ],
        "get_technical_snapshot": [
            {
                "status": "partial",
                "data_date": "2026-11-24",
                "freshness_status": "unavailable",
                "payload": {"ticker": "COMI", "indicators": {"rsi14": 54.2}},
            }
        ],
    }
    draft = _valid_draft(
        answer="RSI14 is a momentum measure.",
        facts=[
            StockQAFact(
                label="RSI14",
                value="54.2",
                source_tool="get_indicator_glossary",
            )
        ],
        disclaimer=ENGLISH_RISK_DISCLAIMER,
    )

    errors = validate_stock_qa_draft(draft, request=request, tool_results=tools)

    assert "requested_glossary_definition_missing" in errors
    assert "current_snapshot_facts_missing" in errors


def _prepared_draft(summary: str, *, decision=None):
    from app.explanation.generator import ExplanationDraft

    return ExplanationDraft(
        summary=summary,
        explanation="Based on the recorded data.",
        facts=[],
        citation_ids=[],
        limitations=[],
        disclaimer=ENGLISH_RISK_DISCLAIMER,
        decision=decision,
    )


def _validate_prepared(draft, mode, expected=None):
    from app.explanation.schemas import (
        DataAvailability,
        EvidenceResult,
        ExplanationLanguage,
    )
    from app.explanation.validator import validate_prepared_explanation_draft

    return validate_prepared_explanation_draft(
        draft,
        mode=mode,
        language=ExplanationLanguage.ENGLISH,
        input_payload={},
        evidence=EvidenceResult(status=DataAvailability.NOT_FOUND),
        expected_decision=expected,
    )


def test_follow_up_draft_with_buy_advice_is_rejected() -> None:
    from app.explanation.schemas import ExplanationMode

    errors = _validate_prepared(
        _prepared_draft("You should buy more shares."), ExplanationMode.FOLLOW_UP
    )
    assert "recommendation_language" in errors


def test_alert_draft_may_mention_the_recommendation_noun() -> None:
    from app.explanation.schemas import ExplanationMode

    errors = _validate_prepared(
        _prepared_draft("The alert fired; the last recommendation was WATCH."),
        ExplanationMode.ALERT,
    )
    assert errors == []


def test_recommendation_draft_may_only_name_its_recorded_decision() -> None:
    from app.explanation.schemas import ExplanationMode
    from app.recommendation.schemas import RecommendationDecision as D

    ok = _validate_prepared(
        _prepared_draft("The engine rated COMI a BUY candidate.", decision=D.BUY),
        ExplanationMode.RECOMMENDATION,
        D.BUY,
    )
    changed = _validate_prepared(
        _prepared_draft("You could buy COMI now.", decision=D.WATCH),
        ExplanationMode.RECOMMENDATION,
        D.WATCH,
    )
    assert ok == []
    assert "recommendation_language" in changed


def test_past_tense_actions_and_buying_pressure() -> None:
    assert find_recommendation_language("Investors bought and sold; others held.") == [
        "bought",
        "held",
        "sold",
    ]
    assert find_recommendation_language("سجل السهم ضغط شراء قوي") == []
    assert find_recommendation_language("Buying pressure increased.") == []


def test_prepared_alert_allows_localized_date_and_time_and_recommendation_allows_third_person_framing() -> None:
    from app.explanation.schemas import (
        DataAvailability,
        EvidenceResult,
        ExplanationLanguage,
        ExplanationMode,
    )
    from app.explanation.validator import validate_prepared_explanation_draft
    from app.recommendation.schemas import RecommendationDecision as D

    alert_errors = validate_prepared_explanation_draft(
        _prepared_draft("تم تفعيل التنبيه بتاريخ 9 ديسمبر 2026 الساعة 16:30."),
        mode=ExplanationMode.ALERT,
        language=ExplanationLanguage.ENGLISH,
        input_payload={"alert": {"triggered_at": "2026-12-09T16:30:00+02:00"}},
        evidence=EvidenceResult(status=DataAvailability.NOT_FOUND),
        expected_decision=None,
    )
    assert alert_errors == []

    rec_errors = _validate_prepared(
        _prepared_draft("النظام يوصي بمتابعة السهم.", decision=D.WATCH),
        ExplanationMode.RECOMMENDATION,
        D.WATCH,
    )
    assert rec_errors == []


def test_indicator_window_numbers_are_allowed_when_indicator_key_is_present() -> None:
    from app.explanation.schemas import (
        DataAvailability,
        EvidenceResult,
        ExplanationLanguage,
        ExplanationMode,
    )
    from app.explanation.validator import validate_prepared_explanation_draft
    from app.recommendation.schemas import RecommendationDecision as D

    errors = validate_prepared_explanation_draft(
        _prepared_draft(
            "Price is below the 20-day SMA and 50-day SMA with 14-day RSI at 57.28.",
            decision=D.WATCH,
        ),
        mode=ExplanationMode.RECOMMENDATION,
        language=ExplanationLanguage.ENGLISH,
        input_payload={"snapshot": {"sma20": 26.9, "sma50": 25.8, "rsi14": 57.279}},
        evidence=EvidenceResult(status=DataAvailability.NOT_FOUND),
        expected_decision=D.WATCH,
    )
    assert errors == []
