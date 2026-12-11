"""Bounded LangGraph for prepared recommendation, alert, and follow-up modes."""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from typing import Annotated, Any, TypedDict
from uuid import uuid4

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, ValidationError

from app.explanation.adapters import AdaptedInput
from app.explanation.context_builder import ContextBuilder, ExplanationContext
from app.explanation.evidence import NewsEvidenceRetriever, build_evidence_query
from app.explanation.generator import ExplanationDraft, ExplanationGenerator
from app.explanation.llm import StructuredLLMError
from app.explanation.memory import MAX_MEMORY_TURNS, memory_entry, merge_memory
from app.explanation.schemas import (
    DataAvailability,
    EvidenceResult,
    ExplanationLanguage,
    ExplanationMode,
    ExplanationResponse,
    ExplanationFailureReason,
)
from app.explanation.validator import (
    find_prepared_draft_issues,
    remove_unsupported_sentences,
    validate_prepared_explanation_draft,
)
from app.recommendation.schemas import RecommendationDecision


logger = logging.getLogger(__name__)
MAX_GRAPH_STEPS = 14
MAX_CORRECTIONS = 20
MAX_EVIDENCE_ITEMS = 30


class ExplanationState(TypedDict, total=False):
    adapted: dict[str, Any]
    evidence: dict[str, Any]
    context: dict[str, str]
    memory: Annotated[list[dict[str, Any]], merge_memory]
    prior_memory: list[dict[str, Any]]
    expected_decision: str | None
    draft: dict[str, Any]
    validation_errors: list[str]
    corrections: list[str]
    rejected_drafts: list[dict[str, Any]]
    retry_count: int
    response: dict[str, Any]


def _adapted(state: ExplanationState) -> AdaptedInput:
    value = state["adapted"]
    as_of = value.get("as_of")
    if isinstance(as_of, str):
        as_of = date.fromisoformat(as_of)
    return AdaptedInput(
        mode=ExplanationMode(value["mode"]),
        ticker=value.get("ticker"),
        as_of=as_of,
        payload=value.get("payload", {}),
        status=DataAvailability(value.get("status", DataAvailability.AVAILABLE.value)),
        limitations=tuple(value.get("limitations", [])),
    )


def _evidence(state: ExplanationState) -> EvidenceResult:
    return EvidenceResult.model_validate(state.get("evidence", {"status": "not_found"}))


def _to_json(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if isinstance(value, dict):
        return {str(key): _to_json(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_to_json(item) for item in value]
    return value


def _query_for(adapted: AdaptedInput):
    payload = adapted.payload
    reasons: list[str] = []
    query_text = ""
    alert_type = None
    if adapted.mode is ExplanationMode.RECOMMENDATION:
        recommendation = payload.get("recommendation", {})
        reasons = [
            str(item)
            for item in [
                *recommendation.get("reasons", []),
                *recommendation.get("watch_reasons", []),
            ]
            if item
        ][:20]
        query_text = " ".join(reasons) or f"{adapted.ticker or ''} company news"
    elif adapted.mode is ExplanationMode.ALERT:
        alert = payload.get("alert", {})
        alert_type = str(alert.get("alert_type", "")) or None
        query_text = " ".join(
            item for item in (str(alert.get("reason", "")), alert_type or "") if item
        )
    else:
        query_text = str(payload.get("question", ""))[:1000]
    return build_evidence_query(
        ticker=adapted.ticker,
        as_of=adapted.as_of,
        query_text=query_text[:1000],
        reasons=reasons,
        alert_type=alert_type,
        limit=10,
    )


def _bound_evidence(retrieved: EvidenceResult) -> EvidenceResult:
    return EvidenceResult(
        status=retrieved.status,
        items=retrieved.items[:MAX_EVIDENCE_ITEMS],
        limitations=list(dict.fromkeys(retrieved.limitations))[:20],
        freshness_seconds=retrieved.freshness_seconds,
    )


def _response_status(adapted: AdaptedInput, evidence: EvidenceResult) -> str:
    if adapted.status is DataAvailability.UNAVAILABLE:
        return "unavailable"
    if adapted.status is DataAvailability.NOT_FOUND:
        return "not_found"
    if (
        adapted.status in {DataAvailability.STALE, DataAvailability.PARTIAL}
        or evidence.status
        in {
            DataAvailability.NOT_FOUND,
            DataAvailability.PARTIAL,
            DataAvailability.UNAVAILABLE,
        }
    ):
        return "partial"
    return "ok"


def _fallback_draft(
    adapted: AdaptedInput,
    expected_decision: RecommendationDecision | None,
    *,
    reason: str,
) -> ExplanationDraft:
    language = ExplanationLanguage(
        adapted.payload.get("language", ExplanationLanguage.ARABIC.value)
    )
    failure_reason = _failure_reason(reason)
    recommendation = adapted.payload.get("recommendation", {})
    raw_reasons = [
        str(item).strip()
        for item in [
            *recommendation.get("reasons", []),
            *recommendation.get("watch_reasons", []),
        ]
        if item
    ]
    reason_labels = {
        "trend": ("الاتجاه", "trend"),
        "volatility": ("التذبذب", "volatility"),
        "momentum": ("الزخم", "momentum"),
        "volume": ("حجم التداول", "trading volume"),
        "support_resistance": ("الدعم والمقاومة", "support and resistance"),
        "bearish_technical_trigger": ("إشارة فنية ضعيفة", "a weak technical signal"),
        "bullish_technical_trigger": ("إشارة فنية قوية", "a strong technical signal"),
        "flagged_snapshot": ("جودة بيانات اللقطة الفنية", "technical data quality"),
        "insufficient_history": ("تاريخ بيانات غير كافٍ", "limited data history"),
        "risk_band": ("مستوى المخاطر", "risk level"),
        "liquidity": ("السيولة", "liquidity"),
        "data_quality": ("جودة البيانات", "data quality"),
    }
    reasons = []
    for item in raw_reasons:
        key = item.casefold().replace(" ", "_")
        # Never expose internal rule keys to end users. Unknown keys are
        # intentionally reduced to a safe generic description.
        label = reason_labels.get(
            key,
            ("قاعدة فنية مسجلة", "a recorded technical rule"),
        )
        localized = label[0] if language is ExplanationLanguage.ARABIC else label[1]
        if localized not in reasons:
            reasons.append(localized)
    reasons = reasons[:3]
    reason_meanings = {
        "الاتجاه": "الاتجاه يصف المسار العام للسعر خلال الفترة الأخيرة.",
        "التذبذب": "التذبذب يصف مدى سرعة واتساع تحرك السعر؛ ارتفاعه يعني حركة أكثر حدة.",
        "الزخم": "الزخم يصف قوة الحركة الأخيرة، وليس ضمان استمرارها.",
        "حجم التداول": "حجم التداول يوضح مدى نشاط التداول والسيولة حول السهم.",
        "الدعم والمقاومة": "الدعم منطقة قد يجد فيها السعر أرضية، والمقاومة منطقة قد يواجه عندها سقفًا.",
        "جودة البيانات": "جودة البيانات توضح إن كانت المدخلات كافية وحديثة للاعتماد عليها.",
        "trend": "Trend describes the recent general direction of price.",
        "volatility": "Volatility describes how sharply and widely the price moves.",
        "momentum": "Momentum describes the strength of the recent move, not a guarantee it will continue.",
        "trading volume": "Trading volume describes activity and liquidity around the stock.",
        "support and resistance": "Support is a possible price floor; resistance is a possible price ceiling.",
        "data quality": "Data quality indicates whether the inputs are complete and recent enough to use.",
    }
    indicators = recommendation.get("indicators", {})
    indicator_labels = {
        "close": "الإغلاق" if language is ExplanationLanguage.ARABIC else "Close",
        "rsi14": "RSI" if language is ExplanationLanguage.ENGLISH else "RSI",
        "adx14": "ADX" if language is ExplanationLanguage.ENGLISH else "ADX",
    }
    indicator_meanings = {
        "close": (
            "يعكس آخر سعر مسجل" if language is ExplanationLanguage.ARABIC
            else "the latest recorded price"
        ),
        "rsi14": (
            "يقارن قوة التحركات الصاعدة والهابطة مؤخرًا" if language is ExplanationLanguage.ARABIC
            else "compares the recent strength of upward and downward moves"
        ),
        "adx14": (
            "يقيس قوة الاتجاه، وليس كونه صاعدًا أو هابطًا" if language is ExplanationLanguage.ARABIC
            else "measures trend strength, not whether the trend is up or down"
        ),
    }
    explanation_facts = [reason_meanings[item] for item in reasons if item in reason_meanings]
    indicator_facts = [
        (
            f"{indicator_labels[key]}: {indicators[key]} — {indicator_meanings[key]}"
        )
        for key in ("close", "rsi14", "adx14")
        if indicators.get(key) is not None
    ]
    reason_text = (
        "، ".join(reasons) or "حالة البيانات والبوابات المسجلة"
        if language is ExplanationLanguage.ARABIC
        else "; ".join(reasons) or "the recorded gates and data status"
    )
    failure_labels = {
        "model_request_failed": (
            "تعذر الوصول إلى نموذج الشرح" if language is ExplanationLanguage.ARABIC
            else "the explanation model request failed"
        ),
        "invalid_structured_response": (
            "أعاد نموذج الشرح استجابة غير صالحة" if language is ExplanationLanguage.ARABIC
            else "the explanation model returned an invalid response"
        ),
        "ungrounded_explanation": (
            "تعذر ربط الشرح بالبيانات المسجلة" if language is ExplanationLanguage.ARABIC
            else "the generated explanation could not be grounded in the recorded data"
        ),
    }
    failure_text = failure_labels[failure_reason]
    if language is ExplanationLanguage.ARABIC:
        summary = (
            f"القرار المسجل: {expected_decision.value}."
            if expected_decision is not None
            else "تعذر إعداد شرح موثوق من السياق المتاح."
        )
        explanation = (
            f"{failure_text}؛ لذلك أُعيد شرح حتمي من السجل: "
            f"القرار {expected_decision.value if expected_decision else 'المسجل'} بسبب {reason_text}."
        )
        limitation = "هذا شرح حتمي من البيانات المسجلة؛ لم يضف استنتاجات أو توصية جديدة."
        disclaimer = "هذا الشرح لأغراض المعلومات ودعم القرار فقط، وليس نصيحة مالية أو ضماناً للأرباح."
    else:
        summary = (
            f"Recorded decision: {expected_decision.value}."
            if expected_decision is not None
            else "A reliable explanation could not be prepared from the available context."
        )
        explanation = (
            f"The explanation model was unavailable because {failure_text}, so this is a deterministic reading "
            f"of the recorded result: decision {expected_decision.value if expected_decision else 'as recorded'} "
            f"based on {reason_text}."
        )
        limitation = "This deterministic fallback uses only recorded gates and indicators; it does not add a new recommendation."
        disclaimer = "This explanation is for information and decision support only; it is not financial advice or a guarantee of profit."
    logger.warning("Explanation fallback used mode=%s reason=%s", adapted.mode.value, reason)
    return ExplanationDraft(
        summary=summary,
        explanation=explanation,
        facts=[*explanation_facts, *indicator_facts],
        citation_ids=[],
        limitations=[limitation],
        disclaimer=disclaimer,
        decision=expected_decision,
        failure_reason=failure_reason,
    )


def _failure_reason(reason: str) -> ExplanationFailureReason:
    errors = set(reason.split(","))
    if "invalid_structured_response" in errors or "invalid_draft_schema" in errors:
        return "invalid_structured_response"
    if "model_request_failed" in errors or "generation_failed" in errors:
        return "model_request_failed"
    return "ungrounded_explanation"


def _generation_failure(exc: Exception) -> str:
    if isinstance(exc, ValidationError):
        return "invalid_structured_response"
    if isinstance(exc, StructuredLLMError) and "invalid structured output" in str(exc).lower():
        return "invalid_structured_response"
    return "model_request_failed"


class ExplanationGraph:
    def __init__(
        self,
        *,
        generator: ExplanationGenerator,
        retriever: NewsEvidenceRetriever,
        checkpointer: Any = None,
    ) -> None:
        self.generator = generator
        self.retriever = retriever
        self.context_builder = ContextBuilder()
        self.graph = self._build(checkpointer)
        # One-shot requests (no thread_id) can never be resumed, so they run
        # without a checkpointer instead of writing unreachable rows.
        # False (not None) so that, run inside the chat turn, it doesn't
        # inherit the chat's checkpointer either.
        self._stateless_graph = (
            self.graph if checkpointer is None else self._build(False)
        )

    def _build(self, checkpointer: Any):
        async def retrieve_evidence(state: ExplanationState) -> dict[str, Any]:
            adapted = _adapted(state)
            try:
                retrieved = await self.retriever.retrieve(_query_for(adapted))
            except Exception:
                retrieved = EvidenceResult(
                    status=DataAvailability.UNAVAILABLE,
                    limitations=["News evidence retrieval is unavailable."],
                )
            return {"evidence": _bound_evidence(retrieved).model_dump(mode="json")}

        async def load_memory(state: ExplanationState) -> dict[str, Any]:
            return {"prior_memory": state.get("memory", [])[-MAX_MEMORY_TURNS:]}

        async def build_context(state: ExplanationState) -> dict[str, Any]:
            adapted = _adapted(state)
            payload = dict(adapted.payload)
            payload["conversation_memory"] = state.get("prior_memory", [])
            adapted = AdaptedInput(
                mode=adapted.mode,
                ticker=adapted.ticker,
                as_of=adapted.as_of,
                payload=payload,
                status=adapted.status,
                limitations=adapted.limitations,
            )
            context = self.context_builder.build(
                adapted,
                _evidence(state),
                memory=state.get("prior_memory", []),
            )
            return {
                "context": {
                    "system_instructions": context.system_instructions,
                    "user_payload": context.user_payload,
                    "evidence_payload": context.evidence_payload,
                    "memory_payload": context.memory_payload,
                }
            }

        async def generate(state: ExplanationState) -> dict[str, Any]:
            adapted = _adapted(state)
            context = ExplanationContext(**state["context"])
            language = ExplanationLanguage(
                adapted.payload.get("language", ExplanationLanguage.ARABIC.value)
            )
            expected_decision = (
                RecommendationDecision(state["expected_decision"])
                if state.get("expected_decision")
                else None
            )
            try:
                draft = await self.generator.generate(
                    context=context,
                    mode=adapted.mode,
                    language=language,
                    expected_decision=expected_decision,
                    validation_errors=state.get("validation_errors", []),
                    corrections=state.get("corrections", []),
                    previous_draft=next(reversed(state.get("rejected_drafts") or []), None),
                    retry=bool(state.get("retry_count")),
                )
                return {"draft": draft.model_dump(mode="json"), "validation_errors": []}
            except Exception as exc:
                logger.warning(
                    "Explanation generation failed mode=%s error=%s: %s",
                    adapted.mode.value, type(exc).__name__, exc,
                )
                return {"draft": {}, "validation_errors": [_generation_failure(exc)]}

        async def validate(state: ExplanationState) -> dict[str, Any]:
            if not state.get("draft") and state.get("validation_errors") in (
                ["model_request_failed"], ["invalid_structured_response"]
            ):
                # Keep the real reason instead of reporting an empty draft's schema.
                return {"validation_errors": list(state.get("validation_errors", []))}
            try:
                draft = ExplanationDraft.model_validate(state.get("draft", {}))
            except ValidationError:
                return {"validation_errors": ["invalid_draft_schema"]}
            adapted = _adapted(state)
            language = ExplanationLanguage(
                adapted.payload.get("language", ExplanationLanguage.ARABIC.value)
            )
            expected = (
                RecommendationDecision(state["expected_decision"])
                if state.get("expected_decision")
                else None
            )
            errors = validate_prepared_explanation_draft(
                draft,
                mode=adapted.mode,
                language=language,
                input_payload=adapted.payload,
                evidence=_evidence(state),
                expected_decision=expected,
            )
            if not errors:
                return {"validation_errors": []}
            issues = find_prepared_draft_issues(
                draft,
                mode=adapted.mode,
                input_payload=adapted.payload,
                evidence=_evidence(state),
                expected_decision=expected,
            )
            # Log the number or word only: the sentence may describe the user's profile.
            logger.warning(
                "Explanation draft rejected mode=%s language=%s retry=%s errors=%s found=%s",
                adapted.mode.value,
                language.value,
                bool(state.get("retry_count")),
                ",".join(errors),
                [f"{issue.code}:{issue.token}" for issue in issues],
            )
            return {
                "validation_errors": errors,
                "corrections": [issue.correction() for issue in issues][:MAX_CORRECTIONS],
                "rejected_drafts": [*state.get("rejected_drafts", []), state["draft"]],
            }

        async def retry(state: ExplanationState) -> dict[str, Any]:
            return {"retry_count": 1}

        async def repair(state: ExplanationState) -> dict[str, Any]:
            """Keep the sound sentences of a rejected draft, newest draft first.

            Also covers a retry that never got an answer (e.g. a rate limit):
            the first draft is still there.
            """
            adapted = _adapted(state)
            expected = (
                RecommendationDecision(state["expected_decision"])
                if state.get("expected_decision")
                else None
            )
            rules = {
                "mode": adapted.mode,
                "input_payload": adapted.payload,
                "evidence": _evidence(state),
                "expected_decision": expected,
            }
            language = ExplanationLanguage(
                adapted.payload.get("language", ExplanationLanguage.ARABIC.value)
            )
            for rejected in reversed(state.get("rejected_drafts", [])):
                draft = remove_unsupported_sentences(
                    ExplanationDraft.model_validate(rejected), **rules
                )
                if draft is not None and not validate_prepared_explanation_draft(
                    draft, language=language, **rules
                ):
                    logger.info("Explanation repaired mode=%s", adapted.mode.value)
                    return {"draft": draft.model_dump(mode="json"), "validation_errors": []}
            return {}

        async def fallback(state: ExplanationState) -> dict[str, Any]:
            adapted = _adapted(state)
            expected = (
                RecommendationDecision(state["expected_decision"])
                if state.get("expected_decision")
                else None
            )
            draft = _fallback_draft(
                adapted,
                expected,
                reason=",".join(state.get("validation_errors", [])) or "invalid_output",
            )
            return {"draft": draft.model_dump(mode="json")}

        async def finalize(state: ExplanationState) -> dict[str, Any]:
            adapted = _adapted(state)
            evidence = _evidence(state)
            draft = ExplanationDraft.model_validate(state["draft"])
            expected = (
                RecommendationDecision(state["expected_decision"])
                if state.get("expected_decision")
                else None
            )
            citations = [
                item for item in evidence.items if item.evidence_id in set(draft.citation_ids)
            ]
            limitations = list(adapted.limitations) + list(evidence.limitations) + draft.limitations
            if adapted.status is DataAvailability.STALE:
                limitations.append(
                    "المصدر سجّل البيانات كقديمة؛ تعامل مع الشرح بحذر."
                    if adapted.payload.get("language", "ar") == "ar"
                    else "The source marked its data as stale; treat this explanation with caution."
                )
            limitations = list(dict.fromkeys(limitations))[:20]
            failure_reason = draft.failure_reason
            response = ExplanationResponse(
                status=("unavailable" if failure_reason else _response_status(adapted, evidence)),
                failure_reason=failure_reason,
                explanation_type=adapted.mode.value,
                ticker=adapted.ticker,
                decision=expected,
                summary=draft.summary,
                explanation=draft.explanation,
                facts=draft.facts,
                citations=citations,
                limitations=limitations,
                disclaimer=(
                    "هذا الشرح لأغراض المعلومات ودعم القرار فقط، وليس نصيحة مالية أو ضماناً للأرباح."
                    if adapted.payload.get("language", "ar") == "ar"
                    else "This explanation is for information and decision support only; it is not financial advice or a guarantee of profit."
                ),
                generated_at=datetime.now(UTC),
            )
            return {
                "response": response.model_dump(mode="json"),
                # Rejected text must not stay in the saved thread.
                "corrections": [],
                "rejected_drafts": [],
            }

        async def save_memory(state: ExplanationState) -> dict[str, Any]:
            adapted = _adapted(state)
            response = ExplanationResponse.model_validate(state["response"])
            question = str(
                adapted.payload.get("question")
                or adapted.payload.get("recommendation", {}).get("ticker", "")
                or adapted.payload.get("alert", {}).get("reason", "")
            )
            return {
                "memory": [
                    memory_entry(
                        mode=adapted.mode.value,
                        ticker=adapted.ticker,
                        question=question,
                        answer=f"{response.summary}\n{response.explanation}",
                    )
                ]
            }

        def after_validation(state: ExplanationState) -> str:
            errors = state.get("validation_errors", [])
            # A provider/network failure (including rate limiting) will not be
            # fixed by immediately sending the same request again. Fall back
            # once and preserve the recorded recommendation.
            if "model_request_failed" in errors:
                return "fallback"
            return "finalize" if not errors else "retry"

        def after_retry(state: ExplanationState) -> str:
            return "repair" if state.get("validation_errors") else "finalize"

        def after_repair(state: ExplanationState) -> str:
            return "fallback" if state.get("validation_errors") else "finalize"

        workflow = StateGraph(ExplanationState)
        workflow.add_node("retrieve_evidence", retrieve_evidence)
        workflow.add_node("load_memory", load_memory)
        workflow.add_node("build_context", build_context)
        workflow.add_node("generate", generate)
        workflow.add_node("validate", validate)
        workflow.add_node("retry", retry)
        workflow.add_node("repair", repair)
        workflow.add_node("fallback", fallback)
        workflow.add_node("finalize", finalize)
        workflow.add_node("save_memory", save_memory)
        workflow.add_edge(START, "retrieve_evidence")
        workflow.add_edge("retrieve_evidence", "load_memory")
        workflow.add_edge("load_memory", "build_context")
        workflow.add_edge("build_context", "generate")
        workflow.add_conditional_edges(
            "generate",
            lambda state: "validate_retry" if state.get("retry_count") else "validate",
            {"validate": "validate", "validate_retry": "validate_retry"},
        )
        workflow.add_conditional_edges(
            "validate", after_validation,
            {"finalize": "finalize", "retry": "retry", "fallback": "fallback"},
        )
        workflow.add_edge("retry", "generate")
        # Route the retry pass through its own validator, then repair, before fallback.
        workflow.add_node("validate_retry", validate)
        workflow.add_conditional_edges(
            "validate_retry", after_retry, {"finalize": "finalize", "repair": "repair"}
        )
        workflow.add_conditional_edges(
            "repair", after_repair, {"finalize": "finalize", "fallback": "fallback"}
        )
        workflow.add_edge("fallback", "finalize")
        workflow.add_edge("finalize", "save_memory")
        workflow.add_edge("save_memory", END)
        return workflow.compile(checkpointer=checkpointer)

    async def ainvoke(
        self,
        *,
        adapted: AdaptedInput,
        user_id: str,
        thread_id: str | None,
        expected_decision: RecommendationDecision | None = None,
    ) -> ExplanationResponse:
        thread_key = f"explanation:{user_id}:{thread_id or uuid4()}"
        graph = self.graph if thread_id else self._stateless_graph
        result = await graph.ainvoke(
            {
                "adapted": {
                    "mode": adapted.mode.value,
                    "ticker": adapted.ticker,
                    "as_of": adapted.as_of.isoformat() if adapted.as_of else None,
                    "payload": _to_json(adapted.payload),
                    "status": adapted.status.value,
                    "limitations": list(adapted.limitations),
                },
                "expected_decision": expected_decision.value if expected_decision else None,
                "retry_count": 0,
                # Do not carry the previous run's errors or drafts into this run.
                "validation_errors": [],
                "corrections": [],
                "rejected_drafts": [],
            },
            config={
                "configurable": {
                    "thread_id": thread_key,
                    "checkpoint_ns": "explanation-v1",
                },
                "recursion_limit": MAX_GRAPH_STEPS,
            },
        )
        return ExplanationResponse.model_validate(result["response"])
