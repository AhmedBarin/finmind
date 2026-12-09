"""Async Groq chat-completions client for structured news analysis."""

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable
from typing import Any

import httpx
from pydantic import SecretStr, ValidationError

from app.core.config import Settings, settings
from app.core.llm_provider import (
    GROQ_CHAT_COMPLETIONS_URL,
    ChatEndpoint,
    can_fall_back,
    log_fallback,
    news_analysis_endpoints,
)
from app.news.analysis_prompt import SYSTEM_PROMPT
from app.news.analysis_schemas import StructuredNewsAnalysis

__all__ = ["GROQ_CHAT_COMPLETIONS_URL", "GroqAnalysisClient", "GroqAnalysisError"]
# Groq's free tier allows only a few analyses a minute. On HTTP 429 wait as long
# as ``retry-after`` asks (capped) and try again, instead of giving up at once.
RATE_LIMIT_RETRIES = 3
MAX_RATE_LIMIT_WAIT_SECONDS = 30.0

logger = logging.getLogger(__name__)


class GroqAnalysisError(RuntimeError):
    """Safe-to-report error raised for Groq request or response failures."""


class GroqAnalysisClient:
    def __init__(
        self,
        *,
        api_key: str | SecretStr | None = None,
        model: str = "",
        timeout_seconds: float = 30.0,
        transport: httpx.AsyncBaseTransport | None = None,
        rate_limit_retries: int = RATE_LIMIT_RETRIES,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        endpoints: list[ChatEndpoint] | None = None,
    ) -> None:
        if endpoints is None:
            if isinstance(api_key, SecretStr):
                api_key = api_key.get_secret_value()
            if not (api_key or "").strip():
                raise ValueError("Groq API key must not be empty")
            if not model.strip():
                raise ValueError("Groq model ID must not be empty")
            endpoints = [
                ChatEndpoint(
                    provider="groq",
                    url=GROQ_CHAT_COMPLETIONS_URL,
                    model=model.strip(),
                    timeout_seconds=timeout_seconds,
                    api_key=SecretStr(api_key or ""),
                )
            ]
        if not endpoints:
            raise ValueError("at least one LLM endpoint is required")

        self.endpoints = endpoints
        self._api_key = endpoints[0].api_key
        self.model_name = endpoints[0].model
        # The endpoint that produced the latest analysis (Groq or the local fallback).
        self.last_endpoint: ChatEndpoint | None = None
        self._timeout_seconds = endpoints[0].timeout_seconds
        self._transport = transport
        self._rate_limit_retries = rate_limit_retries
        self._sleep = sleep

    @classmethod
    def from_settings(
        cls, config: Settings = settings, *, rate_limit_retries: int = RATE_LIMIT_RETRIES
    ) -> "GroqAnalysisClient":
        endpoints = news_analysis_endpoints(config)
        if not endpoints:
            if config.groq_api_key is None or not config.groq_api_key.get_secret_value().strip():
                raise GroqAnalysisError("GROQ_API_KEY is not configured")
            raise GroqAnalysisError("NEWS_ANALYSIS_MODEL is not configured")
        return cls(endpoints=endpoints, rate_limit_retries=rate_limit_retries)

    async def analyze(
        self,
        *,
        article_fields: dict[str, str],
        language: str,
        company_context: dict[str, Any] | None,
        published_at: str | None,
    ) -> StructuredNewsAnalysis:
        user_content = json.dumps(
            {
                "language": language,
                "published_at": published_at,
                "company_context": company_context,
                "article_fields": article_fields,
                "output_schema": StructuredNewsAnalysis.model_json_schema(),
            },
            ensure_ascii=False,
        )
        messages: list[dict[str, str]] = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_content},
        ]
        async with httpx.AsyncClient(
            timeout=self._timeout_seconds,
            transport=self._transport,
        ) as client:
            for attempt in range(2):
                content = ""
                try:
                    response = await self._post(
                        client,
                        body={
                            "messages": messages,
                            "response_format": {"type": "json_object"},
                        },
                    )
                    response.raise_for_status()
                except httpx.HTTPStatusError as exc:
                    status = exc.response.status_code
                    raise GroqAnalysisError(
                        f"{self._provider_label()} returned HTTP {status} while analyzing the article"
                    ) from None
                except httpx.TimeoutException:
                    raise GroqAnalysisError(
                        f"{self._provider_label()} analysis request timed out"
                    ) from None
                except httpx.RequestError:
                    raise GroqAnalysisError(
                        f"Could not reach the {self._provider_label()} API"
                    ) from None

                try:
                    payload = response.json()
                    raw_content = payload["choices"][0]["message"]["content"]
                    if not isinstance(raw_content, str) or not raw_content.strip():
                        raise ValueError("Groq returned an empty message")
                    content = raw_content
                    return StructuredNewsAnalysis.model_validate_json(content)
                except (
                    KeyError,
                    IndexError,
                    TypeError,
                    ValueError,
                    ValidationError,
                ) as exc:
                    if attempt == 1:
                        raise GroqAnalysisError(
                            "Groq returned invalid structured analysis after one retry"
                        ) from exc
                    messages.extend(
                        [
                            {"role": "assistant", "content": content},
                            {
                                "role": "user",
                                "content": (
                                    "Your previous output failed validation. Return a corrected JSON object "
                                    "matching the required schema. Validation issue: "
                                    f"{type(exc).__name__}. Do not add any fields."
                                ),
                            },
                        ]
                    )

        raise GroqAnalysisError("Groq analysis did not produce a result")

    def _provider_label(self) -> str:
        endpoint = self.last_endpoint or self.endpoints[0]
        labels = {
            "cerebras": "Cerebras",
            "nvidia": "NVIDIA",
            "groq": "Groq",
            "gemini": "Gemini",
        }
        return labels.get(endpoint.provider, "The local model")

    async def _post(self, client: httpx.AsyncClient, *, body: dict) -> httpx.Response:
        """POST to the first endpoint that answers.

        With a fallback endpoint configured, a rate-limited or failing provider
        hands over at once. The last endpoint instead waits and retries
        (bounded) while it answers 429.
        """
        for index, endpoint in enumerate(self.endpoints):
            last = index == len(self.endpoints) - 1
            self.last_endpoint = endpoint
            request = endpoint.request(body)
            try:
                for attempt in range(self._rate_limit_retries + 1):
                    response = await client.post(
                        endpoint.url,
                        headers=endpoint.headers(),
                        json=request,
                        timeout=endpoint.timeout_seconds,
                    )
                    if (
                        response.status_code != 429
                        or not last
                        or attempt == self._rate_limit_retries
                    ):
                        break
                    wait_seconds = _retry_after_seconds(response, attempt)
                    logger.warning(
                        "Groq rate limited (HTTP 429); retrying in %.1fs (attempt %d/%d)",
                        wait_seconds,
                        attempt + 1,
                        self._rate_limit_retries,
                    )
                    await self._sleep(wait_seconds)
            except (httpx.TimeoutException, httpx.RequestError) as exc:
                if last:
                    raise
                log_fallback(endpoint, exc, self.endpoints[index + 1])
                continue
            if last or not can_fall_back(response):
                return response
            log_fallback(endpoint, response, self.endpoints[index + 1])
        raise AssertionError("unreachable")  # pragma: no cover


def _retry_after_seconds(response: httpx.Response, attempt: int) -> float:
    try:
        wait = float(response.headers.get("retry-after", ""))
    except ValueError:
        wait = 2.0 * 2**attempt
    return max(0.0, min(wait, MAX_RATE_LIMIT_WAIT_SECONDS))
