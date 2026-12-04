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
from app.agents.news_agent.analysis_tools import NewsAnalysisTools
from app.agents.news_agent.tools import NewsAgentTools
from app.core.config import settings
from app.core.dependencies import get_news_retrieval_tools
from app.explanation.constants import ARABIC_RISK_DISCLAIMER, ENGLISH_RISK_DISCLAIMER
from app.explanation.glossary import get_indicator_glossary
from app.explanation.interfaces import LLMClient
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
from app.news.analysis_service import NewsAnalysisService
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
from app.recommendation.results import build_recommendation_result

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


_REASON_HUMAN_AR: dict[str, str] = {
    "trend": "الاتجاه العام وترتيب المتوسطات المتحركة يحتاجان إلى تحسّن أوضح.",
    "momentum": "الزخم السعري الحالي ما زال ضعيفاً ويحتاج لتحسّن قبل التفكير في الدخول.",
    "volume": "حجم التداول لم يعطِ تأكيداً قوياً بعد.",
    "support_resistance": "السعر قريب نسبياً من المقاومة أو يحتاج إلى نقطة دعم أفضل.",
    "volatility": "درجة التذبذب أعلى من مستوى المخاطرة المناسب لملفك الاستثماري.",
    "extreme_volatility": "التذبذب مرتفع بشكل حاد ويحتاج للهدوء أولاً.",
    "liquidity_rank_unavailable": "بيانات السيولة للسهم غير مكتملة حالياً.",
    "volatility_percentile_unavailable": "بيانات مقارنة التذبذب غير مكتملة حالياً.",
    "valid_snapshot_missing": "لا توجد بيانات فنية مكتملة للسهم في الوقت الحالي.",
    "active_profile_missing": "ملفك الاستثماري غير مكتمل بعد، وهو ضروري لتخصيص التقييم لك.",
    "stale_snapshot": "البيانات الفنية المتاحة قديمة نسبياً وتحتاج لتحديث.",
    "insufficient_history": "التاريخ السعري المتاح غير كافٍ لتكوين صورة فنية كاملة.",
    "flagged_snapshot": "توجد ملاحظة على جودة البيانات الفنية الحالية تستدعي الحذر.",
    "sector_unavailable": "بيانات القطاع غير متوفرة حالياً لمطابقتها مع تفضيلاتك.",
    "liquidity_below_profile_minimum": "سيولة السهم أقل من الحد الأدنى المناسب لملفك.",
    "ticker_excluded": "هذا السهم مستبعد ضمن تفضيلات ملفك الاستثماري.",
    "sector_restricted": "قطاع السهم خارج القطاعات المفضلة في ملفك الاستثماري.",
    "trend_score_unavailable": "تقييم الاتجاه الفني غير متوفر حالياً.",
    "momentum_score_unavailable": "تقييم الزخم الفني غير متوفر حالياً.",
    "support_resistance_score_unavailable": "تقييم مستويات الدعم والمقاومة غير متوفر حالياً.",
    "bearish_technical_trigger": "توجد إشارة فنية سلبية (هبوطية) حالياً تستدعي التريّث.",
}

_REASON_HUMAN_EN: dict[str, str] = {
    "trend": "The price trend and moving-average alignment still need to improve.",
    "momentum": "Momentum is not strong enough yet for a comfortable entry.",
    "volume": "Trading volume has not confirmed the move yet.",
    "support_resistance": "The price needs more room below resistance or a cleaner support level.",
    "volatility": "Volatility is currently above your profile's comfort limit.",
    "extreme_volatility": "Volatility is at an extreme level and needs to cool down first.",
    "liquidity_rank_unavailable": "Liquidity ranking data is currently incomplete.",
    "volatility_percentile_unavailable": "Volatility percentile data is currently incomplete.",
    "valid_snapshot_missing": "A complete technical snapshot is not available right now.",
    "active_profile_missing": "Your investor profile needs to be completed to personalize this view.",
    "stale_snapshot": "The latest technical data is stale and needs a refresh.",
    "insufficient_history": "There is not enough price history yet for a full technical view.",
    "flagged_snapshot": "The latest technical snapshot has a data-quality flag, so extra caution is warranted.",
    "sector_unavailable": "Company sector data is missing for profile matching.",
    "liquidity_below_profile_minimum": "The stock's liquidity is below your profile's minimum.",
    "ticker_excluded": "This stock is excluded by your investor profile.",
    "sector_restricted": "This sector is outside your investor profile preferences.",
    "trend_score_unavailable": "Trend scoring is currently unavailable.",
    "momentum_score_unavailable": "Momentum scoring is currently unavailable.",
    "support_resistance_score_unavailable": "Support/resistance scoring is currently unavailable.",
    "bearish_technical_trigger": "A bearish technical signal is currently active, so patience makes sense.",
}


def _deterministic_rec_summary(recommendation: dict[str, Any], language: str) -> str:
    ticker = str(recommendation.get("ticker", "")).removesuffix(".CA")
    decision = str(recommendation.get("decision", "NO_RECOMMENDATION")).upper()
    confidence = str(recommendation.get("confidence", "Low"))
    reasons = recommendation.get("reasons") or recommendation.get("watch_reasons") or []

    if language == "ar":
        conf_ar = {"High": "مرتفعة", "Medium": "متوسطة", "Low": "منخفضة"}.get(
            confidence, confidence
        )
        openers = {
            "BUY": f"بناءً على المعطيات الفنية وملفك الاستثماري، أرشّح النظر في سهم {ticker} كفرصة مناسبة حالياً (درجة الثقة: {conf_ar}).",
            "WATCH": f"بناءً على الصورة الحالية لسهم {ticker}، أقترح وضعه تحت المراقبة والانتظار حتى تتضح الإشارات أكثر (درجة الثقة: {conf_ar}).",
            "AVOID": f"بناءً على المعطيات الحالية لسهم {ticker}، أنصح حالياً بالتريّث وتجنّب الدخول في السهم في الوقت الراهن (درجة الثقة: {conf_ar}).",
            "EXCLUDED": f"أقترح عدم النظر في سهم {ticker} حالياً لأنه خارج تفضيلات ملفك الاستثماري.",
        }
        parts = [
            openers.get(
                decision,
                f"لا تتوفر صورة مكتملة كافية لتقديم اقتراح واضح بشأن سهم {ticker} حالياً (درجة الثقة: {conf_ar}).",
            )
        ]
        human_reasons = [
            _REASON_HUMAN_AR.get(str(r), str(r).replace("_", " "))
            for r in reasons[:5]
        ]
        if human_reasons:
            parts.append("أهم الأسباب وراء هذا التقييم:")
            parts.extend(f"• {item}" for item in human_reasons)
        if decision in {"AVOID", "WATCH"} and human_reasons:
            parts.append(
                "ما الذي قد يحسّن النظرة لاحقاً؟ تحسّن الإشارات الفنية المذكورة أعلاه مع توفر بيانات محدثة ومستقرة."
            )
        return "\n".join(parts)

    openers_en = {
        "BUY": f"Based on the current technical picture and your profile, I recommend considering {ticker} as a constructive setup right now ({confidence} confidence).",
        "WATCH": f"Based on the current picture for {ticker}, I suggest keeping it on your watchlist and waiting for stronger confirmation ({confidence} confidence).",
        "AVOID": f"Based on the current setup for {ticker}, I recommend holding off and avoiding a new entry for now ({confidence} confidence).",
        "EXCLUDED": f"I suggest skipping {ticker} for now, as it falls outside your investor profile preferences.",
    }
    parts = [
        openers_en.get(
            decision,
            f"There isn't enough complete data to offer a clear suggestion on {ticker} right now ({confidence} confidence).",
        )
    ]
    human_reasons_en = [
        _REASON_HUMAN_EN.get(str(r), str(r).replace("_", " "))
        for r in reasons[:5]
    ]
    if human_reasons_en:
        parts.append("Key reasons behind this view:")
        parts.extend(f"• {item}" for item in human_reasons_en)
    return "\n".join(parts)


class UnifiedCopilotService:
    """Single conversational boundary over the existing deterministic modules."""

    def __init__(
        self,
        *,
        checkpointer: Any = None,
        explanation_service: PreparedExplanationService | None = None,
        llm: LLMClient | None = None,
    ) -> None:
        self.checkpointer = checkpointer
        resolved_llm = llm
        if resolved_llm is None:
            try:
                if settings.groq_api_key:
                    resolved_llm = GroqStructuredLLMClient.from_settings()
            except Exception:
                logger.exception("Failed to initialize GroqStructuredLLMClient for orchestrator")
                resolved_llm = None
        self.llm = resolved_llm
        self.router = SemanticRouter(resolved_llm)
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
            previous = state.get("turns", [])[-10:]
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
            if request.context_hint:
                hint = request.context_hint.get("ticker")
                if isinstance(hint, str) and hint.strip() and not plan.resolved_tickers:
                    canonical = canonicalize_ticker(hint) or to_base_ticker(hint)
                    if canonical:
                        plan = plan.model_copy(update={"resolved_tickers": [canonical]})
                question = request.context_hint.get("question")
                if isinstance(question, str) and question.strip():
                    plan = plan.model_copy(update={"rewritten_question": question.strip()})
                if request.context_hint.get("alert_id") and "alert_explain" not in plan.intents:
                    plan = plan.model_copy(update={"intents": ["alert_explain"], "needs_clarification": False})

            dispatch_hint = dict(request.context_hint or {})
            if "alert_id" not in dispatch_hint and state.get("last_alert_id"):
                dispatch_hint["alert_id"] = state["last_alert_id"]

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
                )[-10:],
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
                    str(request.context_hint.get("alert_id"))
                    if request.context_hint and request.context_hint.get("alert_id")
                    else state.get("last_alert_id")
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
                    config={"configurable": {"thread_id": key, "checkpoint_ns": "orchestrator-v1"}},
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
                from langgraph.graph import END, START, StateGraph

                graph = StateGraph(OrchestratorState)
                graph.add_node("noop", lambda s: s)
                graph.add_edge(START, "noop")
                graph.add_edge("noop", END)
                compiled = graph.compile(checkpointer=self.checkpointer)
                snapshot = await compiled.aget_state(
                    {"configurable": {"thread_id": key, "checkpoint_ns": "orchestrator-v1"}}
                )
                values = snapshot.values if snapshot is not None else None
                if isinstance(values, dict) and values.get("turns"):
                    state = values
            except Exception:
                logger.exception("Failed reading orchestrator state via aget_state")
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
                    logger.exception("Failed reading orchestrator checkpoint history")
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
        glossary_items: list[dict[str, Any]] = []
        for name in indicator_names[:5]:
            defn = get_indicator_glossary(name)
            if defn is not None:
                glossary_items.append(defn.model_dump(mode="json"))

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
                            thread_id=None,
                            style_hint=plan.style_hint,
                        ),
                        user_id=user_id,
                        session=session,
                    )
                    explanation = follow_up.model_dump(mode="json")
                    candidate_reply = explanation.get("explanation") or explanation.get("summary") or ""
                    if candidate_reply and "تعذر إنشاء شرح موثوق" not in candidate_reply and "could not be generated" not in candidate_reply:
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
            defs = [
                defn
                for name in plan.target_indicators
                if (defn := get_indicator_glossary(name)) is not None
            ]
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
        limitations: list[str] = []

        if "news" in plan.intents:
            try:
                news_service = NewsService(session_factory=None, registry=create_default_registry())
                agent = LangChainNewsAgent(
                    session=session,
                    news_tools=NewsAgentTools(news_service),
                    retrieval_tools=get_news_retrieval_tools(),
                    analysis_tools=NewsAnalysisTools(NewsAnalysisService()),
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
            except Exception as exc:
                logger.exception("News dispatch failed")
                limitations.append(f"News unavailable: {type(exc).__name__}")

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
            except Exception as exc:
                logger.exception("Stock Q&A dispatch failed")
                limitations.append(f"Stock Q&A unavailable: {type(exc).__name__}")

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
            except Exception as exc:
                logger.exception("Recommendation dispatch failed")
                limitations.append(f"Recommendation unavailable: {type(exc).__name__}")

        if "alert_explain" in plan.intents:
            try:
                alert_id = context_hint.get("alert_id")
                alert = None
                if alert_id:
                    alert = await session.scalar(
                        select(Alert).where(Alert.id == alert_id, Alert.user_id == user_id)
                    )
                if alert is None:
                    alert = await session.scalar(
                        select(Alert)
                        .where(Alert.user_id == user_id)
                        .order_by(Alert.created_at.desc())
                    )
                if alert is None:
                    limitations.append(
                        "لا توجد تنبيهات مسجلة لحسابك حالياً."
                        if plan.language == "ar"
                        else "No alerts found for your account yet."
                    )
                elif self.explanation_service is not None:
                    alert_payload = (
                        await self.explanation_service.explain_alert(
                            AlertExplanationRequest(
                                alert=AlertResponse.model_validate(alert),
                                language=ExplanationLanguage(plan.language),
                                style_hint=plan.style_hint,
                            ),
                            user_id=user_id,
                            session=session,
                        )
                    ).model_dump(mode="json")
            except Exception as exc:
                logger.exception("Alert explanation dispatch failed")
                limitations.append(f"Alert explanation unavailable: {type(exc).__name__}")

        reply_parts: list[str] = []
        if recommendation:
            exp_text = (
                (explanation_payload or {}).get("explanation")
                or (explanation_payload or {}).get("summary")
                or ""
            )
            is_generic_fallback = (
                not exp_text
                or "تعذر إنشاء شرح موثوق" in exp_text
                or "could not be generated" in exp_text
            )
            if is_generic_fallback:
                reply_parts.append(_deterministic_rec_summary(recommendation, plan.language))
            else:
                reply_parts.append(exp_text)
        if alert_payload:
            alert_text = alert_payload.get("explanation") or alert_payload.get("summary") or ""
            if alert_text:
                reply_parts.append(alert_text)
        if stock_qa:
            qa_text = stock_qa.get("answer") or ""
            if qa_text:
                reply_parts.append(qa_text)
        if news:
            news_text = news.get("answer") or ""
            if news_text:
                reply_parts.append(news_text)
        if not reply_parts:
            if limitations:
                reply_parts.append(limitations[0])
            else:
                reply_parts.append(
                    "لم أجد بيانات كافية للإجابة على هذا السؤال حالياً. جرّب ذكر اسم سهم في البورصة المصرية مثل COMI أو SWDY."
                    if plan.language == "ar"
                    else "I could not find enough stored data to answer that yet. Try mentioning an EGX stock such as COMI or SWDY."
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
