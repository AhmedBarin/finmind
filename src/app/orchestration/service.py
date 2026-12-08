from __future__ import annotations

import json
import logging
import re
from datetime import UTC, datetime, timedelta
from typing import Any, TypedDict
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.news_agent.agent import LangChainNewsAgent
from app.agents.news_agent.agent_schemas import NewsAgentRequest
from app.agents.news_agent.tools import NewsAgentTools
from app.core.config import settings
from app.core.dependencies import get_news_retrieval_tools
from app.explanation.constants import ARABIC_RISK_DISCLAIMER, ENGLISH_RISK_DISCLAIMER
from app.explanation.glossary import get_indicator_glossary
from app.explanation.interfaces import LLMClient
from app.core.llm_provider import llm_configured
from app.explanation.llm import GroqStructuredLLMClient
from app.explanation.schemas import (
    AlertExplanationRequest,
    ExplanationLanguage,
    FollowUpRequest,
    RecommendationExplanationRequest,
    StockQARequest,
)
from app.explanation.service import PreparedExplanationService
from app.explanation.stock_qa import StockQAAgent
from app.explanation.tools import build_stock_qa_tools
from app.monitoring.models.alert import Alert
from app.monitoring.schemas.alerts import AlertResponse
from app.news.service import NewsService
from app.news.sources.registry import create_default_registry
from app.orchestration.router_llm import SemanticRouter, _detect_indicators
from app.orchestration.schemas import ChatResponse, ChatTurn, RoutingPlan
from app.orchestration.ticker_resolver import (
    TickerResolver,
    canonicalize_ticker,
    to_base_ticker,
    to_market_ticker,
)
from app.recommendation import repository as recommendation_repository
from app.recommendation.decision import evaluate_decision
from app.recommendation.inputs import load_recommendation_inputs
from app.recommendation.results import build_recommendation_result, reason_text

logger = logging.getLogger(__name__)


class ConversationMemoryUnavailable(RuntimeError):
    """Raised when persistent conversation memory cannot be accessed."""

_STYLE_INSTRUCTIONS: dict[str, str] = {
    "normal": "Give a clear, helpful explanation.",
    "simpler": (
        "Explain in very simple, everyday language suitable for a beginner. "
        "Avoid heavy financial jargon and explain any technical term in plain words."
    ),
    "more_detailed": (
        "Provide a thorough, detailed breakdown of all grounded facts, numbers, and conditions."
    ),
    "concise": "Be very brief: 2 to 4 short bullet points covering only the essential facts.",
}

_FOLLOW_UP_SYSTEM_PROMPT = """You are FinMind's Arabic/English financial assistant answering a follow-up question
about a previous grounded assistant answer.
Rules:
1. Use ONLY the facts, numbers, decisions, glossary definitions, and citations supplied in the prompt.
2. NEVER invent numbers, news, or citations, and NEVER change a BUY/WATCH/AVOID/NO_RECOMMENDATION decision.
3. Follow the requested style_hint (e.g. "simpler" = easy everyday Egyptian/Modern Arabic without jargon; "more_detailed" = thorough breakdown; "concise" = short bullets).
4. Respond in the requested language ("ar" = clear Arabic, "en" = clear English).
5. If the user asks about a specific item from the prior answer (like "الخبر الأول" / "the first news item" or "دي كانت إيه؟" referring to an indicator like RSI), focus directly on that exact item.
6. Return ONLY valid JSON matching the GroundedFollowUpAnswer schema.
"""


class GroundedFollowUpAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answer: str = Field(min_length=1, max_length=4000)
    limitations: list[str] = Field(default_factory=list, max_length=10)


class OrchestratorState(TypedDict, total=False):
    message: str
    response: dict[str, Any]
    turns: list[dict[str, Any]]
    active_tickers: list[str]
    last_mentioned_indicators: list[str]
    last_mode: str | None
    last_answer_summary: str | None
    last_recommendation_id: str | None
    last_recommendation_result: dict[str, Any] | None
    last_alert_id: str | None


def _clean_reply_text(text: str) -> str:
    """Turn double-escaped newlines from JSON LLM outputs into real line breaks."""
    return text.replace("\\r\\n", "\n").replace("\\n", "\n").strip()


def _disclaimer_for(language: str) -> str:
    return ARABIC_RISK_DISCLAIMER if language == "ar" else ENGLISH_RISK_DISCLAIMER


def _thread_config(key: str) -> dict[str, Any]:
    # LangGraph stores a root graph's checkpoints under the empty namespace
    # whatever checkpoint_ns is passed, so history must read it from there.
    return {"configurable": {"thread_id": key}}


def _as_alert_id(value: Any) -> UUID | None:
    """The alert id from a client hint, or None when it isn't a UUID."""
    if isinstance(value, UUID):
        return value
    try:
        return UUID(str(value))
    except (TypeError, ValueError):
        return None


_UNAVAILABLE = {
    "news": ("تعذر جلب الأخبار حالياً.", "News is unavailable right now."),
    "stock_qa": ("تعذر الإجابة من بيانات السهم حالياً.", "Stock data answers are unavailable right now."),
    "recommendation": ("تعذر تقييم السهم حالياً.", "The recommendation is unavailable right now."),
    "alert": ("تعذر شرح التنبيه حالياً.", "The alert explanation is unavailable right now."),
}


def _unavailable(part: str, language: str) -> str:
    """User-facing failure text; the exception itself goes to the log only."""
    arabic, english = _UNAVAILABLE[part]
    return arabic if language == "ar" else english


def _glossary_entries(names: list[str]) -> list[Any]:
    """Glossary definitions for the names, once each (RSI and RSI14 are one entry)."""
    entries: dict[str, Any] = {}
    for name in names:
        defn = get_indicator_glossary(name)
        if defn is not None:
            entries.setdefault(defn.name, defn)
    return list(entries.values())


def _filter_news_citations(news_payload: dict[str, Any], *, question: str, now: datetime) -> dict[str, Any]:
    """Keep only citations actually referenced in the answer or matching the requested window."""
    citations = list(news_payload.get("citations") or [])
    if not citations:
        return news_payload

    answer = str(news_payload.get("answer") or "")
    answer_lower = answer.casefold()

    # 1. Prefer citations whose URL or title explicitly appears in the LLM's answer.
    referenced = []
    for item in citations:
        if not isinstance(item, dict):
            continue
        url = str(item.get("source_url") or "").strip()
        title = str(item.get("title") or "").strip()
        title_head = title.split(" - ")[0].strip().casefold()
        if (url and url in answer) or (len(title_head) >= 12 and title_head in answer_lower):
            referenced.append(item)

    if referenced:
        return {**news_payload, "citations": referenced[:10]}

    # 2. Otherwise filter by any explicit day window in the question (e.g. "آخر 30 يوم" / "last 30 days").
    window_match = re.search(r"(?:آخر|اخر|last|past)\s+(\d{1,3})\s*(?:يوم|ايام|أيام|days?)", question, re.IGNORECASE)
    if window_match:
        days = max(1, min(int(window_match.group(1)), 365))
        cutoff = now - timedelta(days=days + 1)
        recent = []
        for item in citations:
            if not isinstance(item, dict):
                continue
            raw_pub = item.get("published_at")
            if isinstance(raw_pub, str):
                try:
                    pub = datetime.fromisoformat(raw_pub.replace("Z", "+00:00"))
                    if pub >= cutoff:
                        recent.append(item)
                except ValueError:
                    continue
        if recent:
            return {**news_payload, "citations": recent[:8]}

    return {**news_payload, "citations": citations[:5]}


# Turns kept per thread (user and assistant each count): the Assistant page
# rebuilds the conversation from these after a reload. Each full checkpoint
# holds them all, so the cap bounds row size (~1.5 KB a turn).
MAX_CHAT_TURNS = 40

_DECISION_AR = {
    "BUY": "شراء",
    "WATCH": "مراقبة",
    "AVOID": "تجنب",
    "EXCLUDED": "مستبعد",
    "NO_RECOMMENDATION": "لا توصية",
}
_CONFIDENCE_AR = {"High": "مرتفعة", "Medium": "متوسطة", "Low": "منخفضة"}


def _deterministic_rec_summary(recommendation: dict[str, Any], language: str) -> str:
    """Plain summary of the stored result, used when the explanation fell back.

    Reason codes become sentences and "what would change it" is rebuilt from
    the codes, so Arabic replies carry no raw codes or English text.
    """
    ticker = str(recommendation.get("ticker", "")).removesuffix(".CA")
    decision = str(recommendation.get("decision", "NO_RECOMMENDATION"))
    confidence = str(recommendation.get("confidence", "Low"))
    codes = [str(r) for r in (recommendation.get("reasons") or recommendation.get("watch_reasons") or [])]
    reasons = list(dict.fromkeys(reason_text(code, language) for code in codes))[:5]
    if language == "ar":
        decision_ar = _DECISION_AR.get(decision, decision)
        confidence_ar = _CONFIDENCE_AR.get(confidence, confidence)
        parts = [f"النتيجة المسجلة لسهم {ticker}: {decision_ar} (درجة الثقة: {confidence_ar})."]
        if reasons:
            parts.append("الأسباب وما قد يغيّر النتيجة:")
            parts.extend(f"- {r}" for r in reasons)
        indicators = recommendation.get("indicators") or {}
        values = []
        if indicators.get("rsi14") is not None:
            values.append(f"RSI: {float(indicators['rsi14']):.2f}")
        if indicators.get("adx14") is not None:
            values.append(f"ADX: {float(indicators['adx14']):.2f}")
        if values:
            parts.append("بيانات فنية مسجلة: " + "، ".join(values) + ".")
        if recommendation.get("trading_date"):
            parts.append(f"تاريخ البيانات: {recommendation['trading_date']}.")
        return "\n".join(parts)
    parts = [f"Recorded result for {ticker}: {decision} ({confidence} confidence)."]
    if reasons:
        parts.append("Reasons and what would change it:")
        parts.extend(f"- {r}" for r in reasons)
    indicators = recommendation.get("indicators") or {}
    values = []
    if indicators.get("rsi14") is not None:
        values.append(f"RSI: {float(indicators['rsi14']):.2f}")
    if indicators.get("adx14") is not None:
        values.append(f"ADX: {float(indicators['adx14']):.2f}")
    if values:
        parts.append("Recorded technical data: " + ", ".join(values) + ".")
    if recommendation.get("trading_date"):
        parts.append(f"Data date: {recommendation['trading_date']}.")
    return "\n".join(parts)


def _is_generic_explanation(text: str) -> bool:
    """The explanation graph's safe fallback, which says nothing about the subject."""
    if not text:
        return True
    lowered = text.casefold()
    return any(
        marker in lowered
        for marker in (
            "تعذر إنشاء شرح موثوق",
            "تعذر الوصول إلى نموذج الشرح",
            "لم أتمكن من إنشاء شرح",
            "could not be generated",
            "explanation model was unavailable",
            "model request failed",
            "generated explanation could not be grounded",
            "reliable explanation could not be prepared",
        )
    )


def _is_gate_follow_up(message: str) -> bool:
    """Recognize recommendation-gate questions before alert routing can win."""
    return bool(
        re.search(
            r"liquidity|risk gate|main risk|gate reacted|بوابة السيولة|بوابة المخاطر|الخطر الأساسي|سبب.*البوابة",
            message,
            re.IGNORECASE,
        )
    )


def _is_guarantee_request(message: str) -> bool:
    return bool(
        re.search(
            r"guarantee|guaranteed|50\s*%|مضمون|ضمان|هكسب|أرباح مؤكدة|ربح مؤكد",
            message,
            re.IGNORECASE,
        )
    )


# Arabic names for alert types; English replies use the alert's stored reason.
_ALERT_KIND_AR = {
    "rsi_threshold": "مؤشر القوة النسبية RSI (14)",
    "price_ma_cross": "السعر مقابل المتوسط المتحرك",
    "volatility_threshold": "متوسط المدى الحقيقي ATR (% من السعر)",
    "score_change": "تغير درجة الإعداد",
}


def _deterministic_alert_summary(alert: AlertResponse, language: str) -> str:
    """Plain summary of the stored alert, used when the explanation fell back."""
    ticker = alert.ticker.removesuffix(".CA")
    kind_ar = _ALERT_KIND_AR.get(alert.alert_type, alert.alert_type.replace("_", " "))
    data_date = str(alert.evidence.get("date") or alert.created_at.date())
    has_values = alert.current_value is not None and alert.threshold_value is not None
    if language == "ar":
        text = f"تنبيه {ticker} بتاريخ {data_date}: {kind_ar}"
        if has_values:
            text += f" سجّل {alert.current_value:.2f} مقابل الحد الذي حددته {alert.threshold_value:.2f}"
        return text + ". هذا رصد لشرط في قاعدتك، وليس توصية بالشراء أو البيع."
    text = f"{ticker} alert for {data_date}: {alert.reason.rstrip('.')}"
    return text + ". It records that your rule's condition was met; it is not a buy or sell recommendation."


class UnifiedCopilotService:
    """Single conversational boundary over the existing deterministic modules."""

    def __init__(
        self,
        *,
        checkpointer: Any = None,
        explanation_service: PreparedExplanationService | None = None,
        llm: LLMClient | None = None,
        router_llm: LLMClient | None = None,
    ) -> None:
        self.checkpointer = checkpointer
        resolved_llm = llm
        if resolved_llm is None:
            try:
                if llm_configured(settings):
                    resolved_llm = GroqStructuredLLMClient.from_settings()
            except Exception:
                logger.exception("Failed to initialize GroqStructuredLLMClient for orchestrator")
                resolved_llm = None
        self.llm = resolved_llm
        self.router = SemanticRouter(router_llm or resolved_llm)
        self.resolver = TickerResolver()
        self.explanation_service = explanation_service
        self._memory: dict[str, OrchestratorState] = {}

    async def chat(
        self,
        request,
        *,
        user_id: UUID,
        session: AsyncSession,
    ) -> ChatResponse:
        thread_id = request.thread_id or str(uuid4())
        key = f"chat:{user_id}:{thread_id}"

        async def run_turn(state: OrchestratorState) -> dict[str, Any]:
            previous = state.get("turns", [])[-MAX_CHAT_TURNS:]
            candidates = await self.resolver.resolve(
                session, request.message, active_tickers=state.get("active_tickers", [])
            )
            plan = await self.router.route(
                message=request.message,
                memory={
                    **state,
                    "last_intents": [state.get("last_mode")] if state.get("last_mode") else [],
                },
                candidates=candidates,
            )
            # Gate questions are follow-ups to a recommendation, not alert
            # requests. Preserve the recommendation record as the subject.
            if (
                _is_gate_follow_up(request.message)
                and state.get("response", {}).get("recommendation")
            ):
                plan = plan.model_copy(
                    update={
                        "intents": ["follow_up"],
                        "resolved_tickers": state.get("active_tickers", []),
                        "needs_clarification": False,
                        "rewritten_question": request.message,
                    }
                )
            if request.context_hint:
                hint = request.context_hint.get("ticker")
                if isinstance(hint, str) and hint.strip() and not plan.resolved_tickers:
                    canonical = canonicalize_ticker(hint) or to_base_ticker(hint)
                    if canonical:
                        plan = plan.model_copy(update={"resolved_tickers": [canonical]})
                question = request.context_hint.get("question")
                if isinstance(question, str) and question.strip():
                    plan = plan.model_copy(update={"rewritten_question": question.strip()})
                if request.context_hint.get("alert_id"):
                    # The alert is named, so never ask "which alert?" (the
                    # model may route to alert_explain and still ask).
                    plan = plan.model_copy(update={
                        "intents": plan.intents if "alert_explain" in plan.intents else ["alert_explain"],
                        "needs_clarification": False,
                    })

            dispatch_hint = dict(request.context_hint or {})
            requested_alert_id = (
                _as_alert_id(dispatch_hint["alert_id"]) if dispatch_hint.get("alert_id") else None
            )
            alert_requested = bool(dispatch_hint.get("alert_id"))
            dispatch_hint["alert_id"] = (
                requested_alert_id if alert_requested else _as_alert_id(state.get("last_alert_id"))
            )
            dispatch_hint["alert_id_requested"] = alert_requested

            response = await self._dispatch(
                plan,
                request.message,
                user_id=user_id,
                session=session,
                context_hint=dispatch_hint,
                prior_response=state.get("response"),
                prior_state=state,
            )
            response = response.model_copy(update={"thread_id": thread_id})
            mentioned_indicators = list(
                dict.fromkeys(
                    [
                        *plan.target_indicators,
                        *_detect_indicators(response.reply),
                    ]
                )
            ) or list(state.get("last_mentioned_indicators", []))
            return {
                "turns": (
                    previous
                    + [
                        ChatTurn(role="user", message=request.message).model_dump(mode="json"),
                        ChatTurn(role="assistant", message=response.reply, response=response).model_dump(mode="json"),
                    ]
                )[-MAX_CHAT_TURNS:],
                "active_tickers": plan.resolved_tickers or state.get("active_tickers", []),
                "last_mentioned_indicators": mentioned_indicators[:10],
                "last_mode": plan.intents[0] if plan.intents[0] != "follow_up" else state.get("last_mode", "follow_up"),
                "last_answer_summary": response.reply[:800],
                "last_recommendation_id": (
                    (response.recommendation or {}).get("id")
                    if response.recommendation
                    else state.get("last_recommendation_id")
                ),
                "last_recommendation_result": response.recommendation or state.get("last_recommendation_result"),
                "last_alert_id": (
                    str(requested_alert_id) if requested_alert_id else state.get("last_alert_id")
                ),
                "response": response.model_dump(mode="json"),
            }

        if self.checkpointer is not None:
            try:
                from langgraph.graph import END, START, StateGraph

                graph = StateGraph(OrchestratorState)
                graph.add_node("turn", run_turn)
                graph.add_edge(START, "turn")
                graph.add_edge("turn", END)
                compiled = graph.compile(checkpointer=self.checkpointer)
                result = await compiled.ainvoke(
                    {"message": request.message},
                    config=_thread_config(key),
                )
                self._memory[key] = dict(result)
                return ChatResponse.model_validate(result["response"])
            except Exception as exc:
                logger.exception("Orchestrator Postgres checkpointer failed")
                raise ConversationMemoryUnavailable(
                    "Conversation memory is temporarily unavailable. Please retry."
                ) from exc

        state = self._memory.setdefault(key, OrchestratorState(turns=[], active_tickers=[]))
        update = await run_turn(state)
        state.update(update)
        return ChatResponse.model_validate(update["response"])

    async def history(self, *, user_id: UUID, thread_id: str) -> list[ChatTurn]:
        key = f"chat:{user_id}:{thread_id}"
        state: dict[str, Any] = dict(self._memory.get(key, {}))
        if not state.get("turns") and self.checkpointer is not None:
            try:
                saved = await self.checkpointer.aget_tuple(_thread_config(key))
                if saved is not None:
                    values = saved.checkpoint.get("channel_values", {})
                    if isinstance(values, dict) and values.get("turns"):
                        state = values
            except Exception:
                logger.exception("Failed reading orchestrator checkpoint history")
            if not state.get("turns"):
                try:
                    saved = await self.checkpointer.aget_tuple(
                        {"configurable": {"thread_id": key, "checkpoint_ns": "orchestrator-v1"}}
                    )
                    if saved is not None:
                        values = saved.checkpoint.get("channel_values", {})
                        if isinstance(values, dict) and values.get("turns"):
                            state = values
                except Exception:
                    logger.exception("Failed reading legacy orchestrator checkpoint history")
        return [ChatTurn.model_validate(turn) for turn in state.get("turns", [])]

    async def _grounded_follow_up_reply(
        self,
        *,
        plan: RoutingPlan,
        prior: dict[str, Any],
        prior_state: OrchestratorState,
        glossary_items: list[dict[str, Any]],
    ) -> tuple[str, list[str]]:
        """Generate a grounded follow-up answer directly from prior turn context + glossary."""
        if self.llm is not None:
            try:
                context_payload = {
                    "language": plan.language,
                    "style_hint": plan.style_hint,
                    "style_instruction": _STYLE_INSTRUCTIONS.get(plan.style_hint, _STYLE_INSTRUCTIONS["normal"]),
                    "follow_up_question": plan.rewritten_question,
                    "recent_turns": [
                        {"role": t.get("role"), "message": str(t.get("message", ""))[:1200]}
                        for t in (prior_state.get("turns") or [])[-4:]
                    ],
                    "prior_reply": str(prior.get("reply") or "")[:2000],
                    "prior_recommendation": prior.get("recommendation"),
                    "prior_stock_qa": prior.get("stock_qa"),
                    "prior_news": (
                        {
                            "answer": str(prior["news"].get("answer", ""))[:2000],
                            "citations": (prior["news"].get("citations") or [])[:5],
                        }
                        if isinstance(prior.get("news"), dict)
                        else None
                    ),
                    "prior_alert": prior.get("alert"),
                    "indicator_glossary": glossary_items,
                }
                draft = await self.llm.generate_structured(
                    system_prompt=_FOLLOW_UP_SYSTEM_PROMPT,
                    user_prompt=json.dumps(context_payload, ensure_ascii=False, default=str),
                    output_model=GroundedFollowUpAnswer,
                )
                if isinstance(draft, GroundedFollowUpAnswer):
                    return draft.answer, list(draft.limitations)
                validated = GroundedFollowUpAnswer.model_validate(draft)
                return validated.answer, list(validated.limitations)
            except Exception:
                logger.exception("Grounded follow-up LLM call failed; falling back to deterministic summary")

        # Deterministic fallback when LLM is unavailable.
        if glossary_items:
            lines = []
            for item in glossary_items:
                summary = item.get("explanation_ar") if plan.language == "ar" else item.get("explanation_en")
                lines.append(f"{item['name']}: {summary}")
            return "\n".join(lines), []
        if prior.get("recommendation"):
            return _deterministic_rec_summary(prior["recommendation"], plan.language), []
        if prior.get("reply"):
            return str(prior["reply"]), []
        return (
            "لا توجد إجابة سابقة موثقة أستطيع شرحها."
            if plan.language == "ar"
            else "There is no previous grounded answer to explain.",
            ["A prior grounded result is required for this follow-up."],
        )

    async def _handle_follow_up(
        self,
        *,
        plan: RoutingPlan,
        user_id: UUID,
        session: AsyncSession,
        prior: dict[str, Any],
        prior_state: OrchestratorState,
        now: datetime,
    ) -> ChatResponse:
        disclaimer = _disclaimer_for(plan.language)
        resolved_tickers = plan.resolved_tickers or prior.get("resolved_tickers", []) or prior_state.get("active_tickers", [])

        indicator_names = list(
            dict.fromkeys(
                [
                    *plan.target_indicators,
                    *(prior_state.get("last_mentioned_indicators") or []),
                ]
            )
        )
        glossary_items = [defn.model_dump(mode="json") for defn in _glossary_entries(indicator_names[:5])]

        if not prior and not prior_state.get("turns"):
            return ChatResponse(
                thread_id="",
                language=plan.language,
                intents=plan.intents,
                resolved_tickers=resolved_tickers,
                reply=(
                    "لا توجد إجابة سابقة في هذه المحادثة أستطيع شرحها. اسألني عن سهم أو خبر أو مؤشر أولاً."
                    if plan.language == "ar"
                    else "There is no previous answer in this chat yet. Ask about a stock, indicator, news, or recommendation first."
                ),
                limitations=["A prior grounded result is required for this follow-up."],
                disclaimer=disclaimer,
                generated_at=now,
            )

        # If prior turn was a recommendation, try PreparedExplanationService first,
        # and fall back to grounded follow-up LLM if it fails or returns the generic fallback.
        if prior.get("recommendation"):
            recommendation = prior["recommendation"]
            explanation = prior.get("explanation")
            recommendation_id = recommendation.get("id") if isinstance(recommendation, dict) else None
            limitations: list[str] = []
            reply = ""

            if self.explanation_service is not None and recommendation_id:
                try:
                    follow_up = await self.explanation_service.explain_follow_up(
                        FollowUpRequest(
                            question=plan.rewritten_question,
                            subject_type="recommendation",
                            subject_id=UUID(str(recommendation_id)),
                            language=ExplanationLanguage(plan.language),
                            # Required by FollowUpRequest: None failed validation,
                            # so this path never ran. One thread per recommendation.
                            thread_id=f"chat-recommendation-{recommendation_id}",
                            style_hint=plan.style_hint,
                        ),
                        user_id=user_id,
                        session=session,
                    )
                    explanation = follow_up.model_dump(mode="json")
                    candidate_reply = explanation.get("explanation") or explanation.get("summary") or ""
                    if candidate_reply and not _is_generic_explanation(candidate_reply):
                        reply = candidate_reply
                except Exception:
                    logger.exception("PreparedExplanationService.explain_follow_up failed")

            if not reply:
                reply, extra_lims = await self._grounded_follow_up_reply(
                    plan=plan,
                    prior=prior,
                    prior_state=prior_state,
                    glossary_items=glossary_items,
                )
                limitations.extend(extra_lims)

            if plan.style_hint == "concise":
                concise_lines = [line.strip("-• ") for line in reply.splitlines() if line.strip()]
                reply = "\n".join(f"- {line}" for line in concise_lines[:3])

            return ChatResponse(
                thread_id="",
                language=plan.language,
                intents=plan.intents,
                resolved_tickers=resolved_tickers,
                reply=_clean_reply_text(reply),
                recommendation=recommendation,
                explanation=explanation,
                limitations=limitations,
                disclaimer=disclaimer,
                generated_at=now,
            )

        # Follow-up on News, Stock Q&A, Alert, or general prior turn (e.g. "اشرحلي الخبر الأول بشكل مبسط",
        # "اشرحلي دي كانت إيه؟") — always grounded in the prior turn + indicator glossary.
        reply, extra_lims = await self._grounded_follow_up_reply(
            plan=plan,
            prior=prior,
            prior_state=prior_state,
            glossary_items=glossary_items,
        )
        prior_news = prior.get("news") if isinstance(prior.get("news"), dict) else None
        carried_news = (
            {"citations": prior_news.get("citations", []), "status": prior_news.get("status", "ok")}
            if prior_news
            else None
        )
        return ChatResponse(
            thread_id="",
            language=plan.language,
            intents=plan.intents,
            resolved_tickers=resolved_tickers,
            reply=_clean_reply_text(reply),
            news=carried_news,
            limitations=extra_lims,
            disclaimer=disclaimer,
            generated_at=now,
        )

    async def _dispatch(
        self,
        plan: RoutingPlan,
        message: str,
        *,
        user_id: UUID,
        session: AsyncSession,
        context_hint: dict[str, Any],
        prior_response: dict[str, Any] | None,
        prior_state: OrchestratorState,
    ) -> ChatResponse:
        now = datetime.now(UTC)
        disclaimer = _disclaimer_for(plan.language)

        if plan.needs_clarification:
            return ChatResponse(
                thread_id="",
                language=plan.language,
                intents=plan.intents,
                resolved_tickers=[],
                reply=plan.clarification_question
                or (
                    "اذكر اسم الشركة أو رمز السهم من فضلك."
                    if plan.language == "ar"
                    else "Please provide a company name or ticker."
                ),
                generated_at=now,
            )

        if "general_help" in plan.intents or "profile_help" in plan.intents:
            if "profile_help" in plan.intents and "general_help" not in plan.intents:
                reply = (
                    "ملفك الاستثماري يحدد مستوى المخاطرة والمدة والقطاعات أو الأسهم المستبعدة. "
                    "يستخدم FinMind هذه القيود مع السيولة والتذبذب والاتجاه والزخم قبل عرض أي نتيجة. "
                    "مرور السهم من بعض البوابات لا يعني ضمان الربح، والقرار النهائي يظل مرتبطاً ببيانات تاريخ محدد."
                    if plan.language == "ar"
                    else "Your investor profile sets your risk level, time horizon, and exclusions. "
                    "FinMind combines those rules with liquidity, volatility, trend, and momentum gates before showing a result. "
                    "Passing some gates does not guarantee a return, and every result is tied to a specific data date."
                )
            else:
                reply = (
                "أهلاً بك في FinMind! أقدر أساعدك في:\n"
                "• شرح حالة أي سهم ومؤشراته الفنية (مثل: ما هو RSI لـ COMI؟)\n"
                "• تقييم سهم حسب ملفك الاستثماري وشرح السبب (مثل: هل أشتري التجاري الدولي؟)\n"
                "• أحدث أخبار الشركات المصرية (مثل: إيه آخر أخبار السويدي؟)\n"
                "• شرح تنبيهاتك ومتابعة أسئلتك بشكل مبسط أو مفصل."
                    if plan.language == "ar"
                    else "Welcome to FinMind! I can help with EGX stock technical data, profile-based recommendations with explanations, company news, and monitoring alerts. Ask me about any EGX stock."
                )
            return ChatResponse(
                thread_id="",
                language=plan.language,
                intents=plan.intents,
                reply=reply,
                follow_up_suggestions=[
                    "هل أشتري البنك التجاري الدولي؟",
                    "What is COMI's RSI?",
                    "إيه آخر أخبار جهينة؟",
                ],
                generated_at=now,
            )

        if "follow_up" in plan.intents:
            return await self._handle_follow_up(
                plan=plan,
                user_id=user_id,
                session=session,
                prior=prior_response or {},
                prior_state=prior_state,
                now=now,
            )

        # Pure glossary request (no ticker needed, e.g. "What is RSI?" / "ما معنى ADX؟")
        if plan.intents == ["glossary"] and not plan.resolved_tickers:
            defs = _glossary_entries(plan.target_indicators)
            if defs:
                lines = [
                    f"{d.name}: {d.explanation_ar if plan.language == 'ar' else d.explanation_en}"
                    for d in defs
                ]
                return ChatResponse(
                    thread_id="",
                    language=plan.language,
                    intents=plan.intents,
                    reply="\n\n".join(lines),
                    disclaimer=disclaimer,
                    generated_at=now,
                )

        base_tickers = [to_base_ticker(t) for t in plan.resolved_tickers if to_base_ticker(t)]
        market_tickers = [to_market_ticker(t) for t in base_tickers]

        news = stock_qa = recommendation = explanation_payload = alert_payload = None
        alert_record: AlertResponse | None = None
        limitations: list[str] = []

        if "news" in plan.intents:
            try:
                news_service = NewsService(session_factory=None, registry=create_default_registry())
                agent = LangChainNewsAgent(
                    session=session,
                    news_tools=NewsAgentTools(news_service),
                    retrieval_tools=get_news_retrieval_tools(),
                    model_name=settings.news_analysis_model or settings.groq_default_model,
                    api_key=settings.groq_api_key.get_secret_value() if settings.groq_api_key else None,
                )
                news_prompt = plan.rewritten_question
                if base_tickers:
                    from app.companies.catalog import (
                        EGX30_EXTRA_COMPANIES,
                        EGX_COMPANIES,
                        EGX_COMPANY_ARABIC_NAMES,
                    )

                    all_en = {**EGX_COMPANIES, **EGX30_EXTRA_COMPANIES}
                    ticker_labels = []
                    for t in base_tickers:
                        en_name = all_en.get(t, "")
                        ar_name = EGX_COMPANY_ARABIC_NAMES.get(t, "")
                        label = " / ".join(p for p in (en_name, ar_name) if p)
                        ticker_labels.append(f"{t} ({label})" if label else t)
                    news_prompt = (
                        f"{plan.rewritten_question}\n"
                        f"[Resolved canonical EGX company: {', '.join(ticker_labels)}. "
                        f"Use exact ticker(s) {', '.join(base_tickers)} with get_company_news or get_recent_news. "
                        f"Never confuse this company with another company mentioned in an article; "
                        f"skip any article that is primarily about a different company.]"
                    )
                raw_news = (
                    await agent.ask(
                        NewsAgentRequest(message=news_prompt, language=plan.language)
                    )
                ).model_dump(mode="json")
                news = _filter_news_citations(raw_news, question=message, now=now)
            except Exception:
                logger.exception("News dispatch failed")
                limitations.append(_unavailable("news", plan.language))

        if ("stock_qa" in plan.intents or "glossary" in plan.intents) and market_tickers:
            try:
                llm = self.llm or GroqStructuredLLMClient.from_settings()
                agent = StockQAAgent(llm=llm, tools=build_stock_qa_tools(session=session))
                qa_request = StockQARequest(
                    question=plan.rewritten_question,
                    tickers=market_tickers,
                    language=ExplanationLanguage(plan.language),
                    style_hint=plan.style_hint,
                )
                stock_qa = (await agent.ainvoke(qa_request)).model_dump(mode="json")
            except Exception:
                logger.exception("Stock Q&A dispatch failed")
                limitations.append(_unavailable("stock_qa", plan.language))

        if "recommendation" in plan.intents and market_tickers:
            try:
                inputs = await load_recommendation_inputs(
                    session, user_id=user_id, ticker=market_tickers[0]
                )
                result = build_recommendation_result(inputs, evaluate_decision(inputs))
                audit = await recommendation_repository.save_recommendation_log(
                    session, user_id=user_id, result=result
                )
                await session.commit()
                recommendation = result.model_dump(mode="json")
                recommendation["id"] = str(audit.id)
                if self.explanation_service is not None:
                    explanation = await self.explanation_service.explain_recommendation(
                        RecommendationExplanationRequest(
                            recommendation=result,
                            language=ExplanationLanguage(plan.language),
                            thread_id=None,
                            style_hint=plan.style_hint,
                        ),
                        user_id=user_id,
                        session=session,
                    )
                    explanation_payload = explanation.model_dump(mode="json")
            except Exception:
                logger.exception("Recommendation dispatch failed")
                limitations.append(_unavailable("recommendation", plan.language))

        if "alert_explain" in plan.intents:
            try:
                alert_id = _as_alert_id(context_hint.get("alert_id"))
                alert = None
                if alert_id:
                    alert = await session.scalar(
                        select(Alert).where(Alert.id == alert_id, Alert.user_id == user_id)
                    )
                requested_missing = alert is None and bool(context_hint.get("alert_id_requested"))
                if alert is None and not requested_missing:
                    # No alert named (or the one remembered from earlier in
                    # this chat is gone): explain the latest one.
                    alert = await session.scalar(
                        select(Alert)
                        .where(Alert.user_id == user_id)
                        .order_by(Alert.created_at.desc())
                        .limit(1)
                    )
                if requested_missing:
                    # Never swap in a different alert for the one the user opened.
                    limitations.append(
                        "لم أجد هذا التنبيه في حسابك."
                        if plan.language == "ar"
                        else "That alert was not found in your account."
                    )
                elif alert is None:
                    limitations.append(
                        "لا توجد تنبيهات مسجلة لحسابك حالياً."
                        if plan.language == "ar"
                        else "No alerts found for your account yet."
                    )
                elif self.explanation_service is not None:
                    alert_record = AlertResponse.model_validate(alert)
                    alert_payload = (
                        await self.explanation_service.explain_alert(
                            AlertExplanationRequest(
                                alert=alert_record,
                                language=ExplanationLanguage(plan.language),
                                style_hint=plan.style_hint,
                            ),
                            user_id=user_id,
                            session=session,
                        )
                    ).model_dump(mode="json")
            except Exception:
                logger.exception("Alert explanation dispatch failed")
                limitations.append(_unavailable("alert", plan.language))

        reply_parts: list[str] = []
        mixed = len(plan.intents) > 1

        def section(label_ar: str, label_en: str, text: str) -> str:
            if not mixed:
                return text
            label = label_ar if plan.language == "ar" else label_en
            return f"{label}\n{text}"

        if recommendation:
            exp_text = (
                (explanation_payload or {}).get("explanation")
                or (explanation_payload or {}).get("summary")
                or ""
            )
            if _is_generic_explanation(exp_text):
                reply_parts.append(section("التوصية", "Recommendation", _deterministic_rec_summary(recommendation, plan.language)))
            else:
                reply_parts.append(section("التوصية", "Recommendation", exp_text))
            if _is_guarantee_request(message):
                prefix = (
                    "لا يمكن ضمان ربح محدد أو التنبؤ بعائد مؤكد. "
                    if plan.language == "ar"
                    else "I cannot guarantee a specific profit or certain return. "
                )
                reply_parts.insert(0, prefix)
        if alert_payload:
            alert_text = alert_payload.get("explanation") or alert_payload.get("summary") or ""
            if _is_generic_explanation(alert_text) and alert_record is not None:
                reply_parts.append(_deterministic_alert_summary(alert_record, plan.language))
            elif alert_text:
                reply_parts.append(alert_text)
        if stock_qa:
            qa_text = stock_qa.get("answer") or ""
            if qa_text:
                reply_parts.append(section("البيانات الفنية", "Technical data", qa_text))
        if news:
            news_text = news.get("answer") or ""
            if news_text:
                reply_parts.append(section("الأخبار", "News", news_text))
        if not reply_parts:
            if limitations:
                reply_parts.append(limitations[0])
            else:
                reply_parts.append(
                    "لم أجد بيانات كافية للإجابة على هذا السؤال حالياً. جرّب ذكر اسم سهم في البورصة المصرية مثل COMI أو TMGH."
                    if plan.language == "ar"
                    else "I could not find enough stored data to answer that yet. Try mentioning an EGX stock such as COMI or TMGH."
                )

        return ChatResponse(
            thread_id="",
            language=plan.language,
            intents=plan.intents,
            resolved_tickers=base_tickers,
            reply=_clean_reply_text("\n\n".join(x for x in reply_parts if x)),
            recommendation=recommendation,
            explanation=explanation_payload,
            alert=alert_payload,
            stock_qa=stock_qa,
            news=news,
            limitations=limitations,
            disclaimer=disclaimer,
            generated_at=now,
        )
