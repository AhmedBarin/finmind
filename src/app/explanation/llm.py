"""Groq-backed implementation of the shared structured LLM protocol, with an
optional local fallback model (see ``app.core.llm_provider``)."""

from __future__ import annotations

import json
from dataclasses import replace
from typing import Any, TypeVar

import httpx
from pydantic import BaseModel, SecretStr, ValidationError

from app.core.config import Settings, settings
from app.core.llm_provider import (
    GROQ_CHAT_COMPLETIONS_URL,
    ChatEndpoint,
    chat_endpoints,
    post_chat,
)
from app.explanation.interfaces import LLMClient


ModelT = TypeVar("ModelT", bound=BaseModel)
__all__ = [
    "GROQ_CHAT_COMPLETIONS_URL",
    "GroqStructuredLLMClient",
    "GeminiStructuredLLMClient",
    "StructuredLLMError",
]


class StructuredLLMError(RuntimeError):
    """Safe-to-report error for structured generation failures."""


class GroqStructuredLLMClient(LLMClient):
    def __init__(
        self,
        *,
        api_key: str | SecretStr | None = None,
        model: str = "",
        timeout_seconds: float = 20.0,
        transport: httpx.AsyncBaseTransport | None = None,
        endpoints: list[ChatEndpoint] | None = None,
    ) -> None:
        if endpoints is None:
            secret = (
                api_key.get_secret_value() if isinstance(api_key, SecretStr) else api_key or ""
            )
            if not secret.strip() or not model.strip() or timeout_seconds <= 0:
                raise ValueError("Groq key, model, and positive timeout are required")
            endpoints = [
                ChatEndpoint(
                    provider="groq",
                    url=GROQ_CHAT_COMPLETIONS_URL,
                    model=model.strip(),
                    timeout_seconds=timeout_seconds,
                    api_key=SecretStr(secret),
                )
            ]
        if not endpoints:
            raise ValueError("at least one LLM endpoint is required")
        self.endpoints = endpoints
        self.model_name = endpoints[0].model
        self.timeout_seconds = endpoints[0].timeout_seconds
        self.transport = transport

    @classmethod
    def from_settings(cls, config: Settings = settings) -> "GroqStructuredLLMClient":
        model = (config.explanation_model or "").strip() or config.groq_default_model
        endpoints = chat_endpoints(model, groq_timeout_seconds=20.0, config=config)
        if not endpoints:
            raise StructuredLLMError("GROQ_API_KEY is not configured")
        return cls(endpoints=endpoints)

    async def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        output_model: type[ModelT],
        model_name: str | None = None,
    ) -> ModelT:
        # Groq rejects json_object mode with HTTP 400 unless a message contains
        # the word "json"; callers' prompts don't all say it, so say it here.
        user_content = json.dumps(
            {
                "instruction": "Reply with one JSON object that matches required_output_schema.",
                "request": user_prompt,
                "required_output_schema": output_model.model_json_schema(),
            },
            ensure_ascii=False,
        )
        try:
            endpoints = self.endpoints
            if model_name:
                # An explicit model names a Groq model; the local server always
                # runs its own configured model.
                endpoints = [
                    replace(e, model=model_name) if e.provider == "groq" else e
                    for e in endpoints
                ]
            async with httpx.AsyncClient(
                timeout=self.timeout_seconds, transport=self.transport
            ) as client:
                response, _ = await post_chat(
                    client,
                    endpoints,
                    {
                        "messages": [
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_content},
                        ],
                        "response_format": {"type": "json_object"},
                    },
                )
                response.raise_for_status()
        except httpx.TimeoutException:
            raise StructuredLLMError("Structured generation timed out") from None
        except httpx.HTTPStatusError as exc:
            raise StructuredLLMError(
                f"Structured generation provider returned HTTP {exc.response.status_code}"
            ) from None
        except httpx.RequestError:
            raise StructuredLLMError("Could not reach the structured generation provider") from None

        try:
            content: Any = response.json()["choices"][0]["message"]["content"]
            if not isinstance(content, str) or not content.strip():
                raise ValueError("empty structured response")
            return output_model.model_validate_json(content)
        except (KeyError, IndexError, TypeError, ValueError, ValidationError) as exc:
            raise StructuredLLMError("Provider returned invalid structured output") from exc


class GeminiStructuredLLMClient(LLMClient):
    """Gemini REST client used for recommendation follow-up explanations."""

    BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"

    def __init__(
        self,
        *,
        api_key: str | SecretStr,
        model: str = "gemini-3.5-flash-lite",
        timeout_seconds: float = 30.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        secret = api_key.get_secret_value() if isinstance(api_key, SecretStr) else api_key
        if not secret.strip() or not model.strip() or timeout_seconds <= 0:
            raise ValueError("Gemini key, model, and positive timeout are required")
        self.api_key = secret.strip()
        self.model_name = model.strip()
        self.timeout_seconds = timeout_seconds
        self.transport = transport

    async def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        output_model: type[ModelT],
        model_name: str | None = None,
    ) -> ModelT:
        model = model_name or self.model_name
        url = f"{self.BASE_URL}/{model}:generateContent"
        body = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {
                "responseMimeType": "application/json",
            },
        }
        try:
            async with httpx.AsyncClient(
                timeout=self.timeout_seconds, transport=self.transport
            ) as client:
                response = await client.post(
                    url,
                    headers={"x-goog-api-key": self.api_key, "Content-Type": "application/json"},
                    json=body,
                )
                response.raise_for_status()
                payload = response.json()
        except httpx.TimeoutException:
            raise StructuredLLMError("Gemini structured generation timed out") from None
        except httpx.HTTPStatusError as exc:
            raise StructuredLLMError(
                f"Gemini structured generation returned HTTP {exc.response.status_code}"
            ) from None
        except httpx.RequestError:
            raise StructuredLLMError("Could not reach the Gemini structured generation provider") from None

        try:
            content = payload["candidates"][0]["content"]["parts"][0]["text"]
            if not isinstance(content, str) or not content.strip():
                raise ValueError("empty structured response")
            return output_model.model_validate_json(content)
        except (KeyError, IndexError, TypeError, ValueError, ValidationError) as exc:
            raise StructuredLLMError("Gemini returned invalid structured output") from exc
