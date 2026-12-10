"""Groq-backed implementation of the shared structured LLM protocol, with an
optional local fallback model (see ``app.core.llm_provider``)."""

from __future__ import annotations

import json
import logging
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

logger = logging.getLogger(__name__)

ModelT = TypeVar("ModelT", bound=BaseModel)
__all__ = [
    "GROQ_CHAT_COMPLETIONS_URL",
    "GeminiStructuredLLMClient",
    "GroqStructuredLLMClient",
    "StructuredLLMError",
    "heavy_structured_llm",
]


def _strip_json_fences(content: str) -> str:
    """Remove optional ```json ... ``` wrappers some models emit around JSON."""
    stripped = content.strip()
    if stripped.startswith("```"):
        lines = stripped.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        return "\n".join(lines).strip()
    return stripped


def _structured_user_payload(user_prompt: str, output_model: type[BaseModel]) -> str:
    return json.dumps(
        {
            "instruction": "Reply with one JSON object that matches required_output_schema.",
            "request": user_prompt,
            "required_output_schema": output_model.model_json_schema(),
        },
        ensure_ascii=False,
    )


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
    def from_settings(cls, config: Settings = settings) -> GroqStructuredLLMClient:
        model = (config.explanation_model or "").strip() or config.groq_default_model
        endpoints = chat_endpoints(model, groq_timeout_seconds=20.0, config=config)
        if not endpoints:
            raise StructuredLLMError(
                "No LLM provider configured (set CEREBRAS_API_KEY, GROQ_API_KEY, NVIDIA_API_KEY, GEMINI_API_KEY, or LOCAL_LLM_BASE_URL)"
            )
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
        user_content = _structured_user_payload(user_prompt, output_model)
        endpoints = self.endpoints
        if model_name:
            # An explicit model names a Groq model; the local server always
            # runs its own configured model.
            endpoints = [
                replace(e, model=model_name) if e.provider == "groq" else e
                for e in endpoints
            ]
        payload = {
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_content},
            ],
            "response_format": {"type": "json_object"},
        }
        last_structured_exc: Exception | None = None
        for index, endpoint in enumerate(endpoints):
            try:
                async with httpx.AsyncClient(
                    timeout=endpoint.timeout_seconds, transport=self.transport
                ) as client:
                    response, _ = await post_chat(client, [endpoint], payload)
                    response.raise_for_status()
            except httpx.TimeoutException:
                if index + 1 < len(endpoints):
                    continue
                raise StructuredLLMError("Structured generation timed out") from None
            except httpx.HTTPStatusError as exc:
                if index + 1 < len(endpoints) and exc.response.status_code in {
                    401, 403, 404, 408, 410, 429, 500, 502, 503, 504
                }:
                    continue
                raise StructuredLLMError(
                    f"Structured generation provider returned HTTP {exc.response.status_code}"
                ) from None
            except httpx.RequestError:
                if index + 1 < len(endpoints):
                    continue
                raise StructuredLLMError("Could not reach the structured generation provider") from None

            try:
                content: Any = response.json()["choices"][0]["message"]["content"]
                if not isinstance(content, str) or not content.strip():
                    raise ValueError("empty structured response")
                cleaned = _strip_json_fences(content)
                return output_model.model_validate_json(cleaned)
            except (KeyError, IndexError, TypeError, ValueError, ValidationError) as exc:
                last_structured_exc = exc
                if index + 1 < len(endpoints):
                    logger.warning(
                        "LLM provider %s (%s) returned invalid structured output; trying next provider",
                        endpoint.provider,
                        endpoint.model,
                    )
                    continue
                raise StructuredLLMError("Provider returned invalid structured output") from exc

        raise StructuredLLMError("Provider returned invalid structured output") from last_structured_exc


class GeminiStructuredLLMClient(LLMClient):
    """Gemini REST client for complex explanations/Q&A with optional fallback."""

    BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"

    def __init__(
        self,
        *,
        api_key: str | SecretStr,
        model: str = "gemini-3.5-flash-lite",
        timeout_seconds: float = 30.0,
        transport: httpx.AsyncBaseTransport | None = None,
        fallback: LLMClient | None = None,
    ) -> None:
        secret = api_key.get_secret_value() if isinstance(api_key, SecretStr) else api_key
        if not secret.strip() or not model.strip() or timeout_seconds <= 0:
            raise ValueError("Gemini key, model, and positive timeout are required")
        self.api_key = secret.strip()
        self.model_name = model.strip()
        self.timeout_seconds = timeout_seconds
        self.transport = transport
        self.fallback = fallback

    @classmethod
    def from_settings(
        cls,
        config: Settings = settings,
        *,
        fallback: LLMClient | None = None,
    ) -> GeminiStructuredLLMClient | None:
        if config.llm_force_local:
            return None
        key = config.gemini_api_key
        if key is None or not key.get_secret_value().strip():
            return None
        model = (config.gemini_model or "").strip() or "gemini-3.5-flash-lite"
        return cls(api_key=key, model=model, fallback=fallback)

    async def _generate_with_gemini(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        output_model: type[ModelT],
        model_name: str | None = None,
    ) -> ModelT:
        model = model_name or self.model_name
        url = f"{self.BASE_URL}/{model}:generateContent"
        user_content = _structured_user_payload(user_prompt, output_model)
        body = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_content}]}],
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

    async def generate_structured(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        output_model: type[ModelT],
        model_name: str | None = None,
    ) -> ModelT:
        try:
            return await self._generate_with_gemini(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                output_model=output_model,
                model_name=model_name,
            )
        except StructuredLLMError as exc:
            if self.fallback is None:
                raise
            logger.warning(
                "LLM provider gemini (%s) failed (%s); falling back to %s",
                model_name or self.model_name,
                exc,
                getattr(self.fallback, "model_name", type(self.fallback).__name__),
            )
            return await self.fallback.generate_structured(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                output_model=output_model,
                model_name=None,
            )


def heavy_structured_llm(config: Settings = settings) -> LLMClient:
    """Return Gemini (with Groq/local fallback) for complex tasks, else Groq/local."""
    groq_fallback: LLMClient | None = None
    try:
        groq_fallback = GroqStructuredLLMClient.from_settings(config)
    except StructuredLLMError:
        groq_fallback = None

    gemini = GeminiStructuredLLMClient.from_settings(config, fallback=groq_fallback)
    if gemini is not None:
        return gemini
    if groq_fallback is not None:
        return groq_fallback
    raise StructuredLLMError("Neither GEMINI_API_KEY nor GROQ_API_KEY is configured")
