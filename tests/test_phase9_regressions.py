"""Phase 9 regressions: chat fallback summary, chat history length, the Groq
interview timeout and the favicon."""

from __future__ import annotations

import re
from uuid import uuid4

import httpx
import pytest

from app.investor.llm_extraction import GroqArabicExtractor, build_default_extractor
from app.main import app
from app.orchestration.schemas import ChatRequest
from app.orchestration.service import (
    MAX_CHAT_TURNS,
    UnifiedCopilotService,
    _deterministic_rec_summary,
)
from app.recommendation.results import _REASON_TEXT, _REASON_TEXT_AR, reason_text

_STORED = {
    "ticker": "COMI.CA",
    "decision": "AVOID",
    "confidence": "Low",
    "reasons": ["bearish_technical_trigger", "trend"],
    "what_would_change_it": [
        "A bearish technical condition was detected.",
        "Price and moving-average alignment need to improve.",
    ],
}


def test_arabic_fallback_summary_has_no_codes_or_english() -> None:
    """It printed "bearish_technical_trigger، trend" and English "what would
    change it" sentences inside an Arabic reply."""
    text = _deterministic_rec_summary(_STORED, "ar")
    assert "_" not in text
    assert not re.search(r"[A-Za-z]{3,}", text.replace("COMI", ""))
    assert "تجنب" in text and "منخفضة" in text
    assert _REASON_TEXT_AR["bearish_technical_trigger"] in text
    assert ".CA" not in text


def test_english_fallback_summary_uses_sentences_once() -> None:
    text = _deterministic_rec_summary(_STORED, "en")
    assert "bearish_technical_trigger" not in text
    assert text.count(_REASON_TEXT["trend"]) == 1
    assert "COMI:" in text and "AVOID" in text


def test_every_reason_code_has_arabic_text() -> None:
    assert set(_REASON_TEXT_AR) == set(_REASON_TEXT)
    assert reason_text("brand_new_code", "ar") == "Brand new code."


class _DownLLM:
    async def generate_structured(self, **_: object) -> object:
        raise RuntimeError("provider down")


@pytest.mark.asyncio
async def test_chat_keeps_more_than_five_exchanges() -> None:
    """Only 10 turns were kept, so after a reload the Assistant page showed
    just the last 5 questions."""
    service = UnifiedCopilotService(llm=_DownLLM())
    user_id = uuid4()
    thread = None
    for i in range(12):
        res = await service.chat(
            ChatRequest(message=f"hello {i}", thread_id=thread), user_id=user_id, session=None  # type: ignore[arg-type]
        )
        thread = res.thread_id
    turns = await service.history(user_id=user_id, thread_id=thread)
    assert len(turns) == 24
    assert turns[0].message == "hello 0"
    assert MAX_CHAT_TURNS >= 24


class _GenericAlertExplainer:
    """The explanation graph's fallback, as when the model is rate limited."""

    async def explain_alert(self, request, *, user_id, session):
        text = (
            "تعذر إنشاء شرح موثوق الآن؛ راجع البيانات والقيود المسجلة قبل استخدامها."
            if request.language.value == "ar"
            else "A reliable explanation could not be generated. Review the recorded data and limitations before using it."
        )

        class _Result:
            def model_dump(self, mode: str = "json") -> dict[str, str]:
                return {"summary": text, "explanation": text}

        return _Result()


class _OneAlertSession:
    def __init__(self, alert: object) -> None:
        self.alert = alert

    async def scalar(self, statement: object) -> object:
        return self.alert


class _RoutePlan:
    def __init__(self, language: str) -> None:
        self.language = language

    async def generate_structured(self, **_: object) -> object:
        from app.orchestration.schemas import RoutingPlan

        return RoutingPlan(intents=["alert_explain"], rewritten_question="Explain this alert", language=self.language)


@pytest.mark.asyncio
@pytest.mark.parametrize("language", ["ar", "en"])
async def test_alert_fallback_reply_describes_the_stored_alert(language) -> None:
    """When the explanation fell back, "Explain this alert" answered only
    "a reliable explanation could not be generated"."""
    from datetime import UTC, datetime
    from types import SimpleNamespace

    alert = SimpleNamespace(
        id=uuid4(), rule_id=uuid4(), user_id=uuid4(), ticker="TMGH.CA", alert_type="rsi_threshold",
        severity="CRITICAL", reason="RSI 60.42 is below threshold 99.0",
        evidence={"rsi": 60.42, "date": "2026-12-03"}, current_value=60.42, threshold_value=99.0,
        run_id=None, created_at=datetime(2026, 12, 4, tzinfo=UTC), acknowledged_at=None,
    )
    service = UnifiedCopilotService(llm=_RoutePlan(language), explanation_service=_GenericAlertExplainer())  # type: ignore[arg-type]
    res = await service.chat(
        ChatRequest(message="explain", context_hint={"alert_id": str(alert.id)}),
        user_id=alert.user_id,
        session=_OneAlertSession(alert),  # type: ignore[arg-type]
    )
    assert "could not be generated" not in res.reply and "تعذر إنشاء شرح" not in res.reply
    assert "TMGH" in res.reply and "60.42" in res.reply and "2026-12-03" in res.reply
    if language == "ar":
        assert "99.00" in res.reply and "ليس توصية" in res.reply


def test_groq_interview_extractor_does_not_use_the_ollama_timeout() -> None:
    """The Groq extractor got INVESTOR_LLM_TIMEOUT_SECONDS (180 s, sized for
    Ollama), so a stuck call could hold an interview turn for 3 minutes."""
    extractor = build_default_extractor(groq_api_key="test-key", timeout_seconds=180)
    assert isinstance(extractor, GroqArabicExtractor)
    assert extractor._client.timeout.read == 30.0


@pytest.mark.asyncio
async def test_favicon_is_served() -> None:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        res = await client.get("/favicon.ico")
    assert res.status_code == 308
    assert res.headers["location"] == "/app/favicon.svg"
