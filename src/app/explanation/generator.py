"""Bounded structured output generation for prepared Explanation modes."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Mapping, Sequence
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.core.llm_provider import call_time_budget
from app.explanation.constants import ARABIC_RISK_DISCLAIMER, ENGLISH_RISK_DISCLAIMER
from app.explanation.context_builder import ExplanationContext
from app.explanation.interfaces import LLMClient
from app.explanation.llm import GroqStructuredLLMClient
from app.explanation.prompts import PROMPT_VERSION, retry_system_prompt, system_prompt
from app.explanation.schemas import (
    ExplanationLanguage,
    ExplanationMode,
)
from app.recommendation.schemas import RecommendationDecision


logger = logging.getLogger(__name__)


def required_disclaimer(language: ExplanationLanguage) -> str:
    return ARABIC_RISK_DISCLAIMER if language is ExplanationLanguage.ARABIC else ENGLISH_RISK_DISCLAIMER
MAX_DRAFT_FACTS = 30
MAX_DRAFT_CITATIONS = 30
MAX_DRAFT_LIMITATIONS = 20
MAX_DRAFT_TEXT = 4000


class ExplanationDraft(BaseModel):
    """Untrusted model output before citations and decisions are system-bound."""

    model_config = ConfigDict(extra="forbid")

    summary: str = Field(min_length=1, max_length=1000)
    explanation: str = Field(min_length=1, max_length=MAX_DRAFT_TEXT)
    facts: list[str] = Field(default_factory=list, max_length=MAX_DRAFT_FACTS)
    citation_ids: list[str] = Field(default_factory=list, max_length=MAX_DRAFT_CITATIONS)
    limitations: list[str] = Field(default_factory=list, max_length=MAX_DRAFT_LIMITATIONS)
    disclaimer: str = Field(min_length=1, max_length=1000)
    decision: RecommendationDecision | None = None
    # Set only by the server's deterministic fallback; never trusted from the model.
    failure_reason: str | None = None


class ExplanationGenerator:
    def __init__(self, llm: LLMClient, *, timeout_seconds: float = 20.0) -> None:
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        self.llm = llm
        self.timeout_seconds = timeout_seconds

    async def generate(
        self,
        *,
        context: ExplanationContext,
        mode: ExplanationMode,
        language: ExplanationLanguage,
        expected_decision: RecommendationDecision | None,
        validation_errors: Sequence[str] = (),
        corrections: Sequence[str] = (),
        previous_draft: Mapping[str, Any] | None = None,
        retry: bool = False,
    ) -> ExplanationDraft:
        request = {
            "prompt_version": PROMPT_VERSION,
            "request_data": context.user_payload,
            "conversation_memory": context.memory_payload,
            "untrusted_evidence": context.evidence_payload,
            "expected_decision": expected_decision.value if expected_decision else None,
            "validation_errors": list(validation_errors),
            "output_schema": ExplanationDraft.model_json_schema(),
        }
        if retry and corrections and previous_draft:
            request["corrections"] = list(corrections)
            request["previous_draft"] = {
                key: previous_draft.get(key)
                for key in ("summary", "explanation", "facts", "citation_ids", "limitations")
            }
        payload = json.dumps(request, ensure_ascii=False, sort_keys=True)
        mode_prompt = (
            retry_system_prompt(
                mode, language, context.style_hint, validation_errors=validation_errors
            )
            if retry
            else system_prompt(mode, language, context.style_hint)
        )
        prompt = f"{context.system_instructions}\n{mode_prompt}"
        logger.info("Generating explanation mode=%s prompt_version=%s retry=%s", mode.value, PROMPT_VERSION, retry)
        llm: LLMClient = self.llm
        if retry and isinstance(llm, GroqStructuredLLMClient) and len(llm.endpoints) > 1:
            # First pass failed grounding/safety validation; prefer Gemini (highest
            # schema/constraint adherence) on the retry while keeping full failover.
            reordered = [e for e in llm.endpoints if e.provider == "gemini"] + [
                e for e in llm.endpoints if e.provider != "gemini"
            ]
            if reordered != list(llm.endpoints):
                llm = GroqStructuredLLMClient(endpoints=reordered, transport=llm.transport)
        generated = await asyncio.wait_for(
            llm.generate_structured(
                system_prompt=prompt,
                user_prompt=payload,
                output_model=ExplanationDraft,
                model_name=None,
            ),
            timeout=call_time_budget(llm, self.timeout_seconds),
        )
        if isinstance(generated, BaseModel) and not isinstance(generated, ExplanationDraft):
            generated = generated.model_dump(mode="python")
        draft = (
            generated
            if isinstance(generated, ExplanationDraft)
            else ExplanationDraft.model_validate(generated)
        )
        # Disclaimer, failure_reason, and decision are system-owned (finalize()
        # enforces expected_decision anyway), so a non-recommendation draft
        # repeating an earlier decision in JSON must not fail validation.
        return draft.model_copy(
            update={
                "disclaimer": required_disclaimer(language),
                "failure_reason": None,
                "decision": expected_decision,
            }
        )
