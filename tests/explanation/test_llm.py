from __future__ import annotations

import json

import httpx
import pytest
from pydantic import BaseModel

from app.core.config import Settings
from app.core.llm_provider import call_time_budget
from app.explanation.llm import (
    GeminiStructuredLLMClient,
    GroqStructuredLLMClient,
    StructuredLLMError,
    heavy_structured_llm,
)


class ExampleOutput(BaseModel):
    answer: str


@pytest.mark.asyncio
async def test_groq_structured_client_uses_separate_system_and_user_messages():
    observed = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        observed["authorization"] = request.headers["Authorization"]
        body = json.loads(request.content)
        observed["messages"] = body["messages"]
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": '{"answer":"grounded"}'}}]},
        )

    client = GroqStructuredLLMClient(
        api_key="test-key",
        model="test-model",
        transport=httpx.MockTransport(handler),
    )
    result = await client.generate_structured(
        system_prompt="trusted instruction",
        user_prompt="untrusted user data",
        output_model=ExampleOutput,
    )

    assert result.answer == "grounded"
    assert observed["authorization"] == "Bearer test-key"
    assert observed["messages"][0] == {"role": "system", "content": "trusted instruction"}
    user_message = json.loads(observed["messages"][1]["content"])
    assert user_message["request"] == "untrusted user data"
    assert user_message["required_output_schema"] == ExampleOutput.model_json_schema()


@pytest.mark.asyncio
async def test_groq_structured_client_rejects_invalid_model_output():
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": '{"wrong":"field"}'}}]},
        )

    client = GroqStructuredLLMClient(
        api_key="test-key",
        model="test-model",
        transport=httpx.MockTransport(handler),
    )

    with pytest.raises(StructuredLLMError, match="invalid structured output"):
        await client.generate_structured(
            system_prompt="trusted",
            user_prompt="data",
            output_model=ExampleOutput,
        )


@pytest.mark.asyncio
async def test_gemini_structured_client_parses_generate_content_response():
    observed = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        observed["url"] = str(request.url)
        observed["api_key"] = request.headers["x-goog-api-key"]
        observed["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": '{"answer":"grounded"}'}]}}]},
        )

    client = GeminiStructuredLLMClient(
        api_key="test-key",
        model="gemini-test",
        transport=httpx.MockTransport(handler),
    )
    result = await client.generate_structured(
        system_prompt="trusted instruction",
        user_prompt="untrusted user data",
        output_model=ExampleOutput,
    )

    assert result.answer == "grounded"
    assert "models/gemini-test:generateContent" in observed["url"]
    assert "key=test-key" not in observed["url"]
    assert observed["api_key"] == "test-key"
    assert observed["body"]["systemInstruction"]["parts"][0]["text"] == "trusted instruction"
    user_message = json.loads(observed["body"]["contents"][0]["parts"][0]["text"])
    assert user_message["request"] == "untrusted user data"
    assert user_message["required_output_schema"] == ExampleOutput.model_json_schema()


@pytest.mark.asyncio
async def test_gemini_structured_client_falls_back_on_error():
    async def fail_gemini(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"error": {"message": "rate limited"}})

    async def ok_groq(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": '{"answer":"from-groq"}'}}]},
        )

    fallback = GroqStructuredLLMClient(
        api_key="groq-key",
        model="qwen/qwen3.8-27b",
        timeout_seconds=25.0,
        transport=httpx.MockTransport(ok_groq),
    )
    client = GeminiStructuredLLMClient(
        api_key="gemini-key",
        model="gemini-3.5-flash-lite",
        timeout_seconds=30.0,
        transport=httpx.MockTransport(fail_gemini),
        fallback=fallback,
    )

    assert call_time_budget(client, 20.0) == 55.0
    result = await client.generate_structured(
        system_prompt="trusted",
        user_prompt="question",
        output_model=ExampleOutput,
    )
    assert result.answer == "from-groq"


def test_heavy_structured_llm_prefers_gemini_with_groq_fallback():
    config = Settings(
        database_url="postgresql+asyncpg://localhost/test",
        gemini_api_key="gem-key",
        gemini_model="gemini-3.5-flash-lite",
        groq_api_key="groq-key",
        groq_default_model="qwen/qwen3.8-27b",
    )

    client = heavy_structured_llm(config)
    assert isinstance(client, GeminiStructuredLLMClient)
    assert client.model_name == "gemini-3.5-flash-lite"
    assert isinstance(client.fallback, GroqStructuredLLMClient)
    assert client.fallback.model_name == "qwen/qwen3.8-27b"


def test_heavy_structured_llm_uses_groq_when_gemini_missing():
    config = Settings(
        database_url="postgresql+asyncpg://localhost/test",
        gemini_api_key=None,
        groq_api_key="groq-key",
        groq_default_model="qwen/qwen3.8-27b",
    )

    client = heavy_structured_llm(config)
    assert isinstance(client, GroqStructuredLLMClient)
    assert client.model_name == "qwen/qwen3.8-27b"


def test_groq_client_falls_back_to_default_groq_model():
    config = Settings(
        database_url="postgresql+asyncpg://localhost/test",
        groq_api_key="key",
        explanation_model=None,
        groq_default_model="default-model",
    )

    assert GroqStructuredLLMClient.from_settings(config).model_name == "default-model"


def test_groq_client_requires_api_key():
    config = Settings(
        database_url="postgresql+asyncpg://localhost/test",
        groq_api_key=None,
    )

    with pytest.raises(StructuredLLMError, match="GROQ_API_KEY"):
        GroqStructuredLLMClient.from_settings(config)
