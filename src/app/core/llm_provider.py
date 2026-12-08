"""Which chat-completions endpoints a model call may use, in order.

Groq is the main provider. A local OpenAI-compatible server (Ollama's ``/v1``)
can be configured as a fallback, used when Groq is rate limited, failing or
unreachable, or as the only provider (``LLM_FORCE_LOCAL``) so local testing
never spends the Groq quota. Both speak the same request format, so callers
build one request body and only the URL, key and model change.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

import httpx
from pydantic import SecretStr

from app.core.config import Settings, settings

logger = logging.getLogger(__name__)

GROQ_CHAT_COMPLETIONS_URL = "https://api.groq.com/openai/v1/chat/completions"
GEMINI_OPENAI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai"
GEMINI_CHAT_COMPLETIONS_URL = f"{GEMINI_OPENAI_BASE_URL}/chat/completions"
# Statuses that say "this provider can't answer right now", not "the request is wrong".
FALLBACK_STATUSES = frozenset({408, 429, 500, 502, 503, 504})


@dataclass(frozen=True)
class ChatEndpoint:
    provider: str  # "groq" or "local"
    url: str
    model: str
    timeout_seconds: float
    api_key: SecretStr | None = None
    # Extra request fields this provider needs (e.g. turning thinking off).
    extra: dict = field(default_factory=dict)

    def request(self, body: dict) -> dict:
        return {**body, **self.extra, "model": self.model}

    def headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if self.api_key is not None:
            headers["Authorization"] = f"Bearer {self.api_key.get_secret_value()}"
        return headers


def _has_key(key: SecretStr | None) -> bool:
    return key is not None and bool(key.get_secret_value().strip())


def local_endpoint(config: Settings = settings) -> ChatEndpoint | None:
    base = (config.local_llm_base_url or "").strip().rstrip("/")
    if not base:
        return None
    return ChatEndpoint(
        provider="local",
        url=f"{base}/chat/completions",
        model=config.local_llm_model,
        timeout_seconds=config.local_llm_timeout_seconds,
        extra={} if config.local_llm_think else {"reasoning_effort": "none"},
    )


def gemini_endpoint(
    model: str | None = None,
    *,
    timeout_seconds: float = 30.0,
    config: Settings = settings,
) -> ChatEndpoint | None:
    """OpenAI-compatible Gemini endpoint when GEMINI_API_KEY is configured."""
    if config.llm_force_local or not _has_key(config.gemini_api_key):
        return None
    resolved_model = (model if model is not None else config.gemini_model).strip()
    if not resolved_model:
        return None
    return ChatEndpoint(
        provider="gemini",
        url=GEMINI_CHAT_COMPLETIONS_URL,
        model=resolved_model,
        timeout_seconds=timeout_seconds,
        api_key=config.gemini_api_key,
    )


def chat_endpoints(
    groq_model: str,
    *,
    groq_timeout_seconds: float,
    groq_api_key: str | SecretStr | None = None,
    config: Settings = settings,
) -> list[ChatEndpoint]:
    """Interactive user-facing endpoints: Groq first, Gemini fallback, local last."""
    local = local_endpoint(config)
    if config.llm_force_local:
        return [local] if local else []
    key = groq_api_key if groq_api_key is not None else config.groq_api_key
    if isinstance(key, str):
        key = SecretStr(key)
    endpoints: list[ChatEndpoint] = []
    if _has_key(key) and groq_model.strip():
        endpoints.append(
            ChatEndpoint(
                provider="groq",
                url=GROQ_CHAT_COMPLETIONS_URL,
                model=groq_model.strip(),
                timeout_seconds=groq_timeout_seconds,
                api_key=key,
            )
        )
    gemini = gemini_endpoint(timeout_seconds=max(groq_timeout_seconds, 30.0), config=config)
    if gemini is not None:
        endpoints.append(gemini)
    if local:
        endpoints.append(local)
    return endpoints


def news_analysis_endpoints(config: Settings = settings) -> list[ChatEndpoint]:
    """Background news-analysis endpoints: Gemini first, Groq fallback, local last."""
    local = local_endpoint(config)
    if config.llm_force_local:
        return [local] if local else []
    endpoints: list[ChatEndpoint] = []
    gemini = gemini_endpoint(
        model=config.gemini_news_model,
        timeout_seconds=35.0,
        config=config,
    )
    if gemini is not None:
        endpoints.append(gemini)
    groq_model = (config.news_analysis_model or "").strip()
    if _has_key(config.groq_api_key) and groq_model:
        endpoints.append(
            ChatEndpoint(
                provider="groq",
                url=GROQ_CHAT_COMPLETIONS_URL,
                model=groq_model,
                timeout_seconds=30.0,
                api_key=config.groq_api_key,
            )
        )
    if local:
        endpoints.append(local)
    return endpoints


def call_time_budget(llm: object, default: float) -> float:
    """Seconds an outer ``asyncio.wait_for`` should allow for one model call.

    Feature-level limits are sized for Groq; a local model (or a primary model
    followed by its fallback) needs the combined provider timeouts.
    """
    budget = default
    endpoints = getattr(llm, "endpoints", None)
    if endpoints:
        budget = max(budget, sum(e.timeout_seconds for e in endpoints))
    else:
        timeout_seconds = getattr(llm, "timeout_seconds", None)
        if isinstance(timeout_seconds, (int, float)) and timeout_seconds > 0:
            budget = max(budget, float(timeout_seconds))
    fallback = getattr(llm, "fallback", None)
    if fallback is not None:
        primary_timeout = getattr(llm, "timeout_seconds", default)
        budget = max(budget, float(primary_timeout) + call_time_budget(fallback, default))
    return budget


def llm_configured(config: Settings = settings) -> bool:
    """True when some model provider (Gemini, Groq, or local) can answer."""
    if config.llm_force_local:
        return local_endpoint(config) is not None
    return (
        _has_key(config.gemini_api_key)
        or _has_key(config.groq_api_key)
        or local_endpoint(config) is not None
    )


def can_fall_back(error: Exception | httpx.Response) -> bool:
    """True when the next endpoint is worth trying after this outcome."""
    if isinstance(error, httpx.Response):
        return error.status_code in FALLBACK_STATUSES
    return isinstance(error, (httpx.TimeoutException, httpx.RequestError))


def log_fallback(endpoint: ChatEndpoint, outcome: Exception | httpx.Response, nxt: ChatEndpoint) -> None:
    reason = (
        f"HTTP {outcome.status_code}"
        if isinstance(outcome, httpx.Response)
        else type(outcome).__name__
    )
    logger.warning(
        "LLM provider %s failed (%s); falling back to %s model %s",
        endpoint.provider,
        reason,
        nxt.provider,
        nxt.model,
    )


async def post_chat(
    client: httpx.AsyncClient, endpoints: list[ChatEndpoint], body: dict
) -> tuple[httpx.Response, ChatEndpoint]:
    """POST ``body`` to each endpoint in turn until one gives a usable answer.

    Returns the last response (the caller checks its status) and the endpoint
    that produced it. Network errors from the last endpoint are re-raised.
    """
    if not endpoints:
        raise ValueError("no LLM endpoint is configured")
    for index, endpoint in enumerate(endpoints):
        last = index == len(endpoints) - 1
        try:
            response = await client.post(
                endpoint.url,
                headers=endpoint.headers(),
                json=endpoint.request(body),
                timeout=endpoint.timeout_seconds,
            )
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            if last:
                raise
            log_fallback(endpoint, exc, endpoints[index + 1])
            continue
        if last or not can_fall_back(response):
            return response, endpoint
        log_fallback(endpoint, response, endpoints[index + 1])
    raise AssertionError("unreachable")  # pragma: no cover


def post_chat_sync(
    client: httpx.Client, endpoints: list[ChatEndpoint], body: dict
) -> tuple[httpx.Response, ChatEndpoint]:
    """Synchronous twin of :func:`post_chat`."""
    if not endpoints:
        raise ValueError("no LLM endpoint is configured")
    for index, endpoint in enumerate(endpoints):
        last = index == len(endpoints) - 1
        try:
            response = client.post(
                endpoint.url,
                headers=endpoint.headers(),
                json=endpoint.request(body),
                timeout=endpoint.timeout_seconds,
            )
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            if last:
                raise
            log_fallback(endpoint, exc, endpoints[index + 1])
            continue
        if last or not can_fall_back(response):
            return response, endpoint
        log_fallback(endpoint, response, endpoints[index + 1])
    raise AssertionError("unreachable")  # pragma: no cover
