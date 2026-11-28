"""Unit tests for the unified Groq LLM client (app.core.groq_client)."""

from __future__ import annotations

import json

import httpx
import pytest
from pydantic import BaseModel

from app.core.groq_client import GroqLLMClient, GroqLLMError


class SampleOutput(BaseModel):
    message: str
    score: int


def _mock_response(payload: dict) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": json.dumps(payload),
                    }
                }
            ]
        },
    )


@pytest.mark.asyncio
async def test_groq_llm_client_success() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == "Bearer test-key"
        body = json.loads(request.content)
        assert body["model"] == "gpt-oss-120b"
        assert body["response_format"] == {"type": "json_object"}
        return _mock_response({"message": "hello", "score": 42})

    client = GroqLLMClient(
        api_key="test-key",
        default_model="gpt-oss-120b",
        transport=httpx.MockTransport(handler),
    )

    result = await client.generate_structured(
        system_prompt="You are a helper.",
        user_prompt="Say hi",
        output_model=SampleOutput,
    )

    assert result.message == "hello"
    assert result.score == 42


@pytest.mark.asyncio
async def test_groq_llm_client_retry_on_validation_failure() -> None:
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            # Missing required field 'score'
            return _mock_response({"message": "incomplete"})
        return _mock_response({"message": "fixed", "score": 100})

    client = GroqLLMClient(
        api_key="test-key",
        transport=httpx.MockTransport(handler),
    )

    result = await client.generate_structured(
        system_prompt="sys",
        user_prompt="usr",
        output_model=SampleOutput,
    )

    assert attempts == 2
    assert result.message == "fixed"
    assert result.score == 100


@pytest.mark.asyncio
async def test_groq_llm_client_raises_after_retry_exhaustion() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return _mock_response({"wrong_field": "bad"})

    client = GroqLLMClient(
        api_key="test-key",
        transport=httpx.MockTransport(handler),
    )

    with pytest.raises(GroqLLMError, match="invalid structured output"):
        await client.generate_structured(
            system_prompt="sys",
            user_prompt="usr",
            output_model=SampleOutput,
        )


@pytest.mark.asyncio
async def test_groq_llm_client_http_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": "internal"})

    client = GroqLLMClient(
        api_key="test-key",
        transport=httpx.MockTransport(handler),
    )

    with pytest.raises(GroqLLMError, match="HTTP 500"):
        await client.generate_structured(
            system_prompt="sys",
            user_prompt="usr",
            output_model=SampleOutput,
        )


def test_groq_llm_client_empty_api_key() -> None:
    with pytest.raises(ValueError, match="empty"):
        GroqLLMClient(api_key="   ")
