"""Unified Groq Cloud LLM client implementing the Explanation Agent LLMClient protocol.

This module provides a single, reusable Groq client that:
- Implements the ``LLMClient`` protocol from ``app.explanation.interfaces``
- Uses the Groq OpenAI-compatible chat completions endpoint
- Supports structured output via JSON mode + Pydantic validation
- Falls back gracefully on parse errors (one retry with correction prompt)
"""

from __future__ import annotations

import json
import logging
from typing import TypeVar

import httpx
from pydantic import BaseModel, SecretStr, ValidationError

from app.core.config import Settings, settings

logger = logging.getLogger(__name__)

ModelT = TypeVar("ModelT", bound=BaseModel)

GROQ_CHAT_COMPLETIONS_URL = "https://api.groq.com/openai/v1/chat/completions"


class GroqLLMError(RuntimeError):
    """Raised when a Groq request or response is unusable."""


class GroqLLMClient:
    """Async Groq client satisfying the ``LLMClient`` protocol.

    Parameters
    ----------
    api_key:
        Groq Cloud API key.
    default_model:
        Model ID to use when ``model_name`` is not provided per-call.
    timeout_seconds:
        HTTP request timeout.
    transport:
        Optional ``httpx.AsyncBaseTransport`` for testing.
    """

    def __init__(
        self,
        *,
        api_key: str | SecretStr,
        default_model: str = "openai/gpt-oss-120b",
        timeout_seconds: float = 60.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if isinstance(api_key, SecretStr):
            api_key = api_key.get_secret_value()
        if not api_key.strip():
            raise ValueError("Groq API key must not be empty")
        self._api_key = SecretStr(api_key)
        self._default_model = default_model.strip()
        self._timeout_seconds = timeout_seconds
        self._transport = transport

    @classmethod
    def from_settings(cls, config: Settings = settings) -> GroqLLMClient:
        """Build from application settings."""
        api_key = config.groq_api_key
        if api_key is None or not api_key.get_secret_value().strip():
            raise GroqLLMError("GROQ_API_KEY is not configured")
        model = config.groq_default_model
        return cls(api_key=api_key, default_model=model)

    # ── LLMClient protocol method ────────────────────────────────────────

    async def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        output_model: type[ModelT],
        model_name: str | None = None,
    ) -> ModelT:
        """Generate a structured response parsed into ``output_model``.

        On the first attempt, asks Groq for JSON mode and validates against
        the Pydantic model. If validation fails, retries once with a
        correction prompt. Raises ``GroqLLMError`` on persistent failure.
        """
        model = model_name or self._default_model
        messages: list[dict[str, str]] = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]

        schema_hint = json.dumps(output_model.model_json_schema(), ensure_ascii=False)
        messages[0]["content"] += (
            f"\n\nReturn ONLY a JSON object matching this schema:\n{schema_hint}"
        )

        headers = {
            "Authorization": f"Bearer {self._api_key.get_secret_value()}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

        async with httpx.AsyncClient(
            timeout=self._timeout_seconds,
            transport=self._transport,
        ) as client:
            for attempt in range(2):
                content = ""
                try:
                    response = await client.post(
                        GROQ_CHAT_COMPLETIONS_URL,
                        headers=headers,
                        json={
                            "model": model,
                            "messages": messages,
                            "response_format": {"type": "json_object"},
                        },
                    )
                    response.raise_for_status()
                except httpx.HTTPStatusError as exc:
                    raise GroqLLMError(
                        f"Groq returned HTTP {exc.response.status_code}"
                    ) from None
                except httpx.TimeoutException:
                    raise GroqLLMError("Groq request timed out") from None
                except httpx.RequestError:
                    raise GroqLLMError("Could not reach the Groq API") from None

                try:
                    payload = response.json()
                    raw_content = payload["choices"][0]["message"]["content"]
                    if not isinstance(raw_content, str) or not raw_content.strip():
                        raise ValueError("Groq returned an empty message")
                    content = raw_content
                    return output_model.model_validate_json(content)
                except (
                    KeyError,
                    IndexError,
                    TypeError,
                    ValueError,
                    ValidationError,
                ) as exc:
                    if attempt == 1:
                        raise GroqLLMError(
                            "Groq returned invalid structured output after one retry"
                        ) from exc
                    logger.warning(
                        "Groq structured output validation failed (%s); retrying",
                        type(exc).__name__,
                    )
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

        raise GroqLLMError("Groq did not produce a valid result")  # pragma: no cover
