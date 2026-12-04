from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


IntentName = Literal[
    "stock_qa", "recommendation", "news", "alert_explain", "follow_up",
    "glossary", "profile_help", "general_help",
]


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=4000)
    thread_id: str | None = Field(default=None, min_length=1, max_length=128)
    context_hint: dict[str, Any] | None = None


class RoutingPlan(BaseModel):
    intents: list[IntentName] = Field(default_factory=list, min_length=1, max_length=8)
    rewritten_question: str = Field(min_length=1, max_length=4000)
    resolved_tickers: list[str] = Field(default_factory=list, max_length=5)
    target_indicators: list[str] = Field(default_factory=list, max_length=10)
    style_hint: Literal["normal", "simpler", "more_detailed", "concise"] = "normal"
    language: Literal["ar", "en"] = "en"
    needs_clarification: bool = False
    clarification_question: str | None = None


class ChatResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    thread_id: str
    language: Literal["ar", "en"]
    intents: list[IntentName]
    resolved_tickers: list[str] = Field(default_factory=list)
    reply: str
    recommendation: Any | None = None
    explanation: Any | None = None
    stock_qa: Any | None = None
    news: Any | None = None
    alert: Any | None = None
    follow_up_suggestions: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    disclaimer: str | None = None
    generated_at: datetime


class ChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    message: str
    response: ChatResponse | None = None


class ChatHistoryResponse(BaseModel):
    thread_id: str
    turns: list[ChatTurn] = Field(default_factory=list)

