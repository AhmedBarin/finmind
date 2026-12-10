"""Which chat-completions endpoints a model call may use, in order.

FinMind distributes load across up to four cloud OpenAI-compatible providers
(Cerebras, Groq, NVIDIA NIM, Google Gemini) plus an optional local server
(Ollama's ``/v1``):

- Interactive user-facing tasks (Copilot, Stock Q&A, Explanation, Interview):
  Cerebras (gpt-oss-120b) -> Groq (openai/gpt-oss-120b) -> Gemini -> NVIDIA NIM -> local.
- Background news analysis:
  Gemini (gemini-3.5-flash-lite) -> NVIDIA NIM -> Cerebras -> Groq -> local.

When any provider hits a rate/quota limit, rejects credentials/models, times out,
or fails at the network layer, the next configured provider answers at once.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

import httpx
from pydantic import SecretStr

from app.core.config import Settings, settings

logger = logging.getLogger(__name__)

GROQ_CHAT_COMPLETIONS_URL = "https://api.groq.com/openai/v1/chat/completions"
CEREBRAS_BASE_URL = "https://api.cerebras.ai/v1"
CEREBRAS_CHAT_COMPLETIONS_URL = f"{CEREBRAS_BASE_URL}/chat/completions"
NVIDIA_BASE_URL = "https://integrate.api.nvidia.com/v1"
NVIDIA_CHAT_COMPLETIONS_URL = f"{NVIDIA_BASE_URL}/chat/completions"
GEMINI_OPENAI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai"
GEMINI_CHAT_COMPLETIONS_URL = f"{GEMINI_OPENAI_BASE_URL}/chat/completions"
# Statuses that say "try the next provider", not "the prompt itself is invalid (400)".
FALLBACK_STATUSES = frozenset({401, 403, 404, 408, 410, 429, 500, 502, 503, 504})


@dataclass(frozen=True)
class ChatEndpoint:
    provider: str  # "cerebras", "groq", "nvidia", "gemini", or "local"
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


def cerebras_endpoint(
    model: str | None = None,
    *,
    timeout_seconds: float = 20.0,
    config: Settings = settings,
) -> ChatEndpoint | None:
    """Cerebras endpoint when CEREBRAS_API_KEY is configured."""
    if config.llm_force_local or not _has_key(config.cerebras_api_key):
        return None
    resolved_model = (model if model is not None else config.cerebras_model).strip()
    if not resolved_model:
        return None
    return ChatEndpoint(
        provider="cerebras",
        url=CEREBRAS_CHAT_COMPLETIONS_URL,
        model=resolved_model,
        timeout_seconds=timeout_seconds,
        api_key=config.cerebras_api_key,
    )


def nvidia_endpoint(
    model: str | None = None,
    *,
    timeout_seconds: float = 25.0,
    config: Settings = settings,
) -> ChatEndpoint | None:
    """NVIDIA NIM endpoint when NVIDIA_API_KEY is configured."""
    if config.llm_force_local or not _has_key(config.nvidia_api_key):
        return None
    resolved_model = (model if model is not None else config.nvidia_model).strip()
    if not resolved_model:
        return None
    return ChatEndpoint(
        provider="nvidia",
        url=NVIDIA_CHAT_COMPLETIONS_URL,
        model=resolved_model,
        timeout_seconds=timeout_seconds,
        api_key=config.nvidia_api_key,
        extra={"chat_template_kwargs": {"enable_thinking": False}},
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


def _groq_endpoint(
    model: str,
    *,
    timeout_seconds: float,
    api_key: str | SecretStr | None = None,
    config: Settings = settings,
) -> ChatEndpoint | None:
    key = api_key if api_key is not None else config.groq_api_key
    if isinstance(key, str):
        key = SecretStr(key)
    if _has_key(key) and model.strip():
        return ChatEndpoint(
            provider="groq",
            url=GROQ_CHAT_COMPLETIONS_URL,
            model=model.strip(),
            timeout_seconds=timeout_seconds,
            api_key=key,
        )
    return None


def chat_endpoints(
    groq_model: str,
    *,
    groq_timeout_seconds: float,
    groq_api_key: str | SecretStr | None = None,
    config: Settings = settings,
) -> list[ChatEndpoint]:
    """Interactive user-facing endpoints: Cerebras -> Groq -> Gemini -> NVIDIA -> local."""
    local = local_endpoint(config)
    if config.llm_force_local:
        return [local] if local else []

    candidates = [
        cerebras_endpoint(timeout_seconds=min(groq_timeout_seconds, 20.0), config=config),
        _groq_endpoint(groq_model, timeout_seconds=groq_timeout_seconds, api_key=groq_api_key, config=config),
        gemini_endpoint(timeout_seconds=max(groq_timeout_seconds, 30.0), config=config),
        nvidia_endpoint(timeout_seconds=max(groq_timeout_seconds, 25.0), config=config),
        local,
    ]
    return [ep for ep in candidates if ep is not None]


def news_analysis_endpoints(config: Settings = settings) -> list[ChatEndpoint]:
    """Background news endpoints: Gemini -> NVIDIA -> Cerebras -> Groq -> local."""
    local = local_endpoint(config)
    if config.llm_force_local:
        return [local] if local else []

    groq_model = (config.news_analysis_model or "").strip()
    candidates = [
        gemini_endpoint(model=config.gemini_news_model, timeout_seconds=35.0, config=config),
        nvidia_endpoint(model=config.nvidia_news_model, timeout_seconds=35.0, config=config),
        cerebras_endpoint(timeout_seconds=30.0, config=config),
        _groq_endpoint(groq_model, timeout_seconds=30.0, config=config),
        local,
    ]
    return [ep for ep in candidates if ep is not None]


def call_time_budget(llm: object, default: float) -> float:
    """Seconds an outer ``asyncio.wait_for`` should allow for one model call.

    Feature-level limits are sized for a single cloud call; multi-provider
    fallback chains or slow local models need the combined endpoint budgets.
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
    """True when at least one model provider (Cerebras, Groq, NVIDIA, Gemini, or local) can answer."""
    if config.llm_force_local:
        return local_endpoint(config) is not None
    return (
        _has_key(config.cerebras_api_key)
        or _has_key(config.groq_api_key)
        or _has_key(config.nvidia_api_key)
        or _has_key(config.gemini_api_key)
        or local_endpoint(config) is not None
    )


def can_fall_back(error: Exception | httpx.Response) -> bool:
    """True when the next endpoint is worth trying after this outcome."""
    if isinstance(error, httpx.Response):
        return error.status_code in FALLBACK_STATUSES
    return isinstance(error, (httpx.TimeoutException, httpx.RequestError))


def _describe_failure(outcome: Exception | httpx.Response) -> str:
    if not isinstance(outcome, httpx.Response):
        return type(outcome).__name__
    status = outcome.status_code
    if status == 429:
        retry_after = outcome.headers.get("retry-after")
        rem_req = (
            outcome.headers.get("x-ratelimit-remaining-requests-minute")
            or outcome.headers.get("x-ratelimit-remaining-requests")
        )
        rem_tok = (
            outcome.headers.get("x-ratelimit-remaining-tokens-minute")
            or outcome.headers.get("x-ratelimit-remaining-tokens")
        )
        parts = ["HTTP 429 rate/quota limit"]
        if rem_req is not None:
            parts.append(f"rem_req={rem_req}")
        if rem_tok is not None:
            parts.append(f"rem_tok={rem_tok}")
        if retry_after is not None:
            parts.append(f"retry_after={retry_after}s")
        return " ".join(parts)
    if status in {401, 403}:
        return f"HTTP {status} invalid/rejected API key"
    if status in {404, 410}:
        return f"HTTP {status} model unavailable/deprecated"
    return f"HTTP {status}"


def log_fallback(endpoint: ChatEndpoint, outcome: Exception | httpx.Response, nxt: ChatEndpoint) -> None:
    reason = _describe_failure(outcome)
    status = outcome.status_code if isinstance(outcome, httpx.Response) else None
    log_fn = logger.error if status in {401, 403, 404, 410} else logger.warning
    log_fn(
        "LLM provider %s (%s) failed (%s); falling back to %s (%s)",
        endpoint.provider,
        endpoint.model,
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
