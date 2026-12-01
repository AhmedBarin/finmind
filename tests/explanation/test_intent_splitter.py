from __future__ import annotations

import pytest

from app.explanation.intent_splitter import QuestionIntent, split_question_intent


@pytest.mark.parametrize(
    ("question", "intent"),
    [
        ("What is the RSI value?", QuestionIntent.DESCRIPTIVE),
        ("ما قيمة مؤشر RSI؟", QuestionIntent.DESCRIPTIVE),
        ("Should I buy COMI?", QuestionIntent.RECOMMENDATION),
        ("Can I enter TMGH now?", QuestionIntent.RECOMMENDATION),
        ("كيف يبدو سلوك السهم، وهل يمكنني الدخول؟", QuestionIntent.MIXED),
        ("هل أشتري سهم COMI؟", QuestionIntent.RECOMMENDATION),
        ("Explain RSI and should I buy COMI?", QuestionIntent.MIXED),
        ("ما قيمة RSI، وهل أشتري السهم؟", QuestionIntent.MIXED),
        ("Hello there", QuestionIntent.AMBIGUOUS),
    ],
)
def test_classifies_english_and_arabic_questions(
    question: str, intent: QuestionIntent
) -> None:
    result = split_question_intent(question)

    assert result.intent is intent


def test_mixed_question_splits_descriptive_and_recommendation_parts() -> None:
    result = split_question_intent("What is RSI and should I buy COMI?")

    assert result.intent is QuestionIntent.MIXED
    assert result.descriptive_question == "What is RSI"
    assert result.recommendation_question == "should I buy COMI?"


def test_splitter_preserves_ambiguous_clauses_and_does_not_invent_routes() -> None:
    result = split_question_intent("What is RSI and tell me something")

    assert result.intent is QuestionIntent.AMBIGUOUS
    assert result.descriptive_question is None
    assert result.recommendation_question is None


def test_empty_question_is_ambiguous() -> None:
    assert split_question_intent("  ").intent is QuestionIntent.AMBIGUOUS


@pytest.mark.parametrize(
    "question",
    [
        "ما قيمة RSI بعد آخر جلسة؟",
        "اعرض بيانات المتابعة للسهم",
        "ما قيمة RSI لأربعة أيام؟",
        "How long has COMI been holding above SMA50?",
    ],
)
def test_descriptive_words_containing_short_stems_stay_descriptive(question: str) -> None:
    assert split_question_intent(question).intent is QuestionIntent.DESCRIPTIVE


@pytest.mark.parametrize(
    "question",
    ["هل أبيعه؟", "هل أحتفظ بالسهم؟", "هل الشراء مناسب الآن؟", "Should I hold COMI?"],
)
def test_advisory_questions_still_route_to_recommendation(question: str) -> None:
    assert split_question_intent(question).intent is QuestionIntent.RECOMMENDATION
