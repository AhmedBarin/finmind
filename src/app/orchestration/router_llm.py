from __future__ import annotations

import json
import re
from typing import Any, Protocol

from app.explanation.intent_splitter import QuestionIntent, split_question_intent
from app.explanation.interfaces import LLMClient
from app.orchestration.schemas import RoutingPlan
from app.orchestration.ticker_resolver import canonicalize_ticker

_INDICATOR_PATTERNS: tuple[tuple[str, str], ...] = (
    ("RSI14", r"\brsi(?:14)?\b|مؤشر القوة النسبية"),
    ("MACD", r"\bmacd\b|الماكد"),
    ("ADX14", r"\badx(?:14)?\b"),
    ("ATR14", r"\batr(?:14)?\b|التذبذب"),
    ("SMA20", r"\bsma\s*20\b|متوسط\s*20"),
    ("SMA50", r"\bsma\s*50\b|متوسط\s*50"),
    ("SMA200", r"\bsma\s*200\b|متوسط\s*200"),
    ("BOLLINGER", r"\bbollinger\b|\bbb\b|بولينجر"),
    ("VOLUME", r"\bvolume\b|حجم التداول|السيولة"),
    ("MOMENTUM", r"\bmomentum\b|الزخم"),
    ("Support/Resistance", r"support\s*(?:and|&)\s*resistance|support|resistance|الدعم|المقاومة"),
    ("Trend Regime", r"\btrend\b|trend regime|الاتجاه|الترند|حالة السوق"),
    ("SETUP_SCORE", r"\bsetup\s*score\b|درجة الإعداد|التقييم الفني"),
)

_STYLE_SIMPLER_RE = re.compile(r"ببساطة|بشكل\s+مبسط|مبسط|ابسط|أبسط|simpler|simple|eli5|easy\s+terms", re.IGNORECASE)
_STYLE_DETAILED_RE = re.compile(r"أكتر|اكتر|بالتفصيل|تفاصيل\s+أكتر|more\s+detail|detailed|in\s+depth|elaborate", re.IGNORECASE)
_STYLE_CONCISE_RE = re.compile(r"باختصار|مختصر|brief|concise|short|tldr", re.IGNORECASE)

_PURE_FOLLOW_UP_RE = re.compile(
    r"اشرحلي\s+(?:بشكل\s+مبسط|أكتر|اكتر|باختصار|دي|ده|الخبر|التوصية|التنبيه)|"
    r"اشرح\s+(?:لي\s+)?(?:بشكل\s+مبسط|أكتر|اكتر|الخبر|دي|ده)|"
    r"دي\s+كانت\s+(?:اي|إيه|ايه)|ده\s+كان\s+(?:اي|إيه|ايه)|"
    r"يعني\s+(?:اي|إيه|ايه)\s*(?:دي|ده|كده|الكلام)|"
    r"^(?:بشكل\s+مبسط|ببساطة|أكتر|اكتر|باختصار|وضح\s+أكتر|وضحلي)\s*[؟?]?$|"
    r"\b(?:explain\s+(?:more|simpler|that|this|the\s+first|it)|what\s+(?:was|is)\s+that|simplify\s+(?:it|that)|elaborate)\b",
    re.IGNORECASE,
)

_ROUTER_SYSTEM_PROMPT = """You are FinMind's semantic router for an Egyptian Exchange (EGX) investing copilot.
Return ONLY valid JSON matching the RoutingPlan schema. Never calculate indicators or make buy/sell decisions.

Valid intents (choose one or more):
- "follow_up": The user refers to the previous assistant answer or asks to simplify, elaborate, clarify a term/item from the last message (e.g. "اشرحلي بشكل مبسط", "اشرحلي أكتر", "اشرحلي الخبر الأول بشكل مبسط", "اشرحلي دي كانت إيه؟", "explain that simpler", "what was that?"). ONLY use when conversation memory has a prior turn.
- "recommendation": The user asks whether to buy, sell, hold, avoid, enter, or evaluate a stock for their profile (e.g. "هل أشتري البنك التجاري الدولي؟", "should I buy COMI?").
- "stock_qa": The user asks about a stock's stored technical data, price, RSI, MACD, ADX, trend, regime, volatility, liquidity, support/resistance, or compares stocks (e.g. "What is COMI's RSI?", "ما وضع السويدي؟").
- "news": The user asks for company news, headlines, events, or disclosures (e.g. "إيه آخر أخبار TMG؟", "latest news on JUFO").
- "alert_explain": The user asks about a monitoring alert or why an alert triggered (e.g. "اشرحلي آخر تنبيه").
- "glossary": The user ONLY asks what a financial indicator means in general WITHOUT asking about a specific stock (e.g. "What is RSI?" or "ما معنى ADX؟"). If a specific stock is mentioned (e.g. "What is COMI's RSI?"), use "stock_qa" instead.
- "profile_help": The user asks about their investor profile or wants to change risk/horizon preferences.
- "general_help": Greetings ("أهلاً", "hi") or general capability questions ("تقدر تساعدني في إيه؟").

Rules:
1. Canonical tickers ONLY in resolved_tickers (e.g. "COMI", "TMGH", "SWDY", "JUFO") — NEVER company names like "CIB" or "TMG". Always prefer candidate_tickers when provided.
2. Resolve coreferences using memory (turns, active_tickers, last_mentioned_indicators, last_answer_summary) and write a clear standalone `rewritten_question`.
3. Detect `style_hint`: "simpler" ("بشكل مبسط"/"ببساطة"/"simpler"), "more_detailed" ("أكتر"/"بالتفصيل"/"more detail"), "concise" ("باختصار"/"brief"), else "normal".
4. Set `language` to "ar" if the message contains Arabic, else "en".
5. Set `needs_clarification` to false for "follow_up", "glossary", "profile_help", and "general_help". Only set `needs_clarification=true` when the user asks for stock-specific data/recommendation/news with NO ticker in the message AND NO active_tickers in memory.
"""


def _detect_style(text: str) -> str:
    if _STYLE_SIMPLER_RE.search(text):
        return "simpler"
    if _STYLE_DETAILED_RE.search(text):
        return "more_detailed"
    if _STYLE_CONCISE_RE.search(text):
        return "concise"
    return "normal"


def _detect_indicators(text: str) -> list[str]:
    found: list[str] = []
    for name, pattern in _INDICATOR_PATTERNS:
        if re.search(pattern, text, re.IGNORECASE):
            found.append(name)
    return found


def _canonicalize_tickers(raw_tickers: list[str], candidates: list[str]) -> list[str]:
    result: list[str] = []
    for raw in [*candidates, *raw_tickers]:
        canonical = canonicalize_ticker(raw)
        if canonical and canonical not in result:
            result.append(canonical)
    return result[:5]


def _compact_memory(memory: dict[str, Any]) -> dict[str, Any]:
    turns = []
    for turn in (memory.get("turns") or [])[-6:]:
        turns.append(
            {
                "role": turn.get("role"),
                "message": str(turn.get("message", ""))[:600],
            }
        )
    return {
        "turns": turns,
        "active_tickers": memory.get("active_tickers", []),
        "last_mode": memory.get("last_mode"),
        "last_mentioned_indicators": memory.get("last_mentioned_indicators", []),
        "last_answer_summary": str(memory.get("last_answer_summary") or "")[:600],
    }


class RouterLLM(Protocol):
    async def route(self, *, message: str, memory: dict, candidates: list[str]) -> RoutingPlan: ...


class SemanticRouter:
    """Flexible LLM-first semantic router with deterministic safety guardrails."""

    def __init__(self, llm: LLMClient | None = None) -> None:
        self.llm = llm

    async def route(self, *, message: str, memory: dict, candidates: list[str]) -> RoutingPlan:
        text = message.strip()
        lower = text.casefold()
        arabic = bool(re.search(r"[\u0600-\u06ff]", text))
        has_prior = bool(memory.get("last_intents") or memory.get("turns") or memory.get("last_mode"))
        detected_style = _detect_style(text)
        detected_indicators = _detect_indicators(text)
        explicit = split_question_intent(text).intent
        is_pure_follow_up = has_prior and bool(_PURE_FOLLOW_UP_RE.search(text)) and explicit not in {
            QuestionIntent.RECOMMENDATION,
            QuestionIntent.MIXED,
        }

        if self.llm is not None:
            try:
                plan = await self.llm.generate_structured(
                    system_prompt=_ROUTER_SYSTEM_PROMPT,
                    user_prompt=json.dumps(
                        {
                            "message": text,
                            "memory": _compact_memory(memory),
                            "candidate_tickers": candidates,
                        },
                        ensure_ascii=False,
                    ),
                    output_model=RoutingPlan,
                )
                canonical_tickers = _canonicalize_tickers(plan.resolved_tickers, candidates)
                style_hint = detected_style if detected_style != "normal" else plan.style_hint
                indicators = list(dict.fromkeys([*detected_indicators, *plan.target_indicators]))[:10]
                intents = list(plan.intents)

                if is_pure_follow_up:
                    intents = ["follow_up"]
                elif explicit in {QuestionIntent.RECOMMENDATION, QuestionIntent.MIXED} and "recommendation" not in intents:
                    # Deterministic safety guardrail: an explicit buy/sell request
                    # can never be downgraded to general_help or stock_qa only.
                    intents = ["recommendation", *[i for i in intents if i != "general_help"]]
                    intents = list(dict.fromkeys(intents))

                # If a stock ticker is present and the user asked about an indicator
                # (e.g. "What is COMI's RSI?"), ensure stock_qa runs instead of glossary-only.
                if canonical_tickers and intents == ["glossary"]:
                    intents = ["stock_qa"]

                needs_clarification = plan.needs_clarification
                # These are general educational/profile questions and must not
                # be sent to stock tools merely because a financial word appears.
                general_glossary = (
                    not canonical_tickers
                    and bool(re.search(r"ما معنى|يعني إيه|يعني ايه|what is|what are|meaning of", text, re.IGNORECASE))
                    and bool(re.search(r"الزخم|المقاومة|الدعم|السيولة|التذبذب|rsi|macd|adx|atr|momentum|support|resistance", text, re.IGNORECASE))
                )
                profile_question = bool(
                    re.search(r"investor profile|my profile|ملفي الاستثماري|بروفايلي|ملفك الاستثماري", text, re.IGNORECASE)
                )
                if general_glossary:
                    intents = ["glossary"]
                elif profile_question and not canonical_tickers:
                    intents = ["profile_help"]
                # alert_explain never needs a ticker: without an alert id the
                # latest alert is explained.
                if any(i in {"follow_up", "glossary", "general_help", "profile_help", "alert_explain"} for i in intents):
                    needs_clarification = False
                elif explicit in {QuestionIntent.RECOMMENDATION, QuestionIntent.MIXED}:
                    needs_clarification = not bool(canonical_tickers)
                elif not canonical_tickers and any(i in {"stock_qa", "recommendation", "news"} for i in intents):
                    needs_clarification = True

                return plan.model_copy(
                    update={
                        "intents": intents,
                        "resolved_tickers": canonical_tickers,
                        "target_indicators": indicators,
                        "style_hint": style_hint,
                        "language": "ar" if arabic else plan.language,
                        "needs_clarification": needs_clarification,
                        "clarification_question": (
                            plan.clarification_question
                            or (
                                "اذكر اسم الشركة أو رمز السهم (مثل COMI أو TMGH) من فضلك."
                                if arabic
                                else "Please mention a company name or EGX ticker (for example COMI or TMGH)."
                            )
                        )
                        if needs_clarification
                        else None,
                    }
                )
            except Exception:
                # Routing must remain available when the optional LLM provider is down.
                pass

        # Deterministic fallback path (used in unit tests without an LLM and on provider outage).
        canonical_candidates = _canonicalize_tickers([], candidates)
        if is_pure_follow_up or (
            has_prior
            and re.search(r"اشرحلي|اشرح|explain|follow.?up|دي كانت|ده كان|this mean|more|مبسط|ببساطة", lower)
            and explicit not in {QuestionIntent.RECOMMENDATION, QuestionIntent.MIXED}
        ):
            intents = ["follow_up"]
        elif re.search(r"خبر|اخبار|أخبار|news|headline|حدث", lower):
            intents = ["news"]
            if explicit in {QuestionIntent.RECOMMENDATION, QuestionIntent.MIXED}:
                intents = ["news", "recommendation"]
        elif explicit in {QuestionIntent.RECOMMENDATION, QuestionIntent.MIXED} or re.search(
            r"\b(?:buy|sell|hold|avoid|recommend)\b|شراء|بيع|احتفظ|توصية|اشتري|أشتري", lower
        ):
            intents = ["recommendation"]
            if re.search(r"news|خبر|اخبار|أخبار", lower):
                intents = ["news", "recommendation"]
        elif re.search(r"alert|تنبيه|انذار|إنذار", lower):
            intents = ["alert_explain"]
        elif detected_indicators or re.search(r"what is|meaning|glossary|معنى|يعني|مؤشر|rsi|macd|adx|atr|sma", lower):
            if canonical_candidates:
                intents = ["stock_qa"]
            else:
                intents = ["glossary" if re.search(r"معنى|what is|meaning|يعني", lower) else "stock_qa"]
        elif re.search(
            r"investor profile|my profile|ملفي الاستثماري|بروفايلي|ملفك الاستثماري",
            lower,
            re.IGNORECASE,
        ):
            intents = ["profile_help"]
        elif re.search(r"hello|hi|hey|اهلا|أهلا|مرحبا|مساعدة|help|تقدر", lower):
            intents = ["general_help"]
        else:
            intents = ["stock_qa"] if canonical_candidates else ["general_help"]

        needs_clarification = not canonical_candidates and intents[0] in {"stock_qa", "recommendation", "news"}
        return RoutingPlan(
            intents=intents,
            rewritten_question=text,
            resolved_tickers=canonical_candidates,
            target_indicators=detected_indicators,
            style_hint=detected_style,
            language="ar" if arabic else "en",
            needs_clarification=needs_clarification,
            clarification_question=(
                "اذكر اسم الشركة أو رمز السهم (مثل COMI أو TMGH) من فضلك."
                if arabic
                else "Please mention a company name or EGX ticker (for example COMI or TMGH)."
            )
            if needs_clarification
            else None,
        )
