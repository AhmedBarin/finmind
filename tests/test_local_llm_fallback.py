"""Local model fallback: Groq first, a local OpenAI-compatible server (Ollama)
when Groq is rate limited or down, or the local server only (LLM_FORCE_LOCAL)."""

from __future__ import annotations

import json

import httpx
import pytest
from pydantic import BaseModel

from app.core.config import Settings
from app.core.llm_provider import chat_endpoints, llm_configured
from app.explanation.llm import GroqStructuredLLMClient, StructuredLLMError
from app.investor.llm_extraction import GroqArabicExtractor, build_default_extractor
from app.news.groq_client import GroqAnalysisClient, GroqAnalysisError

LOCAL = "http://localhost:11434/v1"


def _settings(**overrides) -> Settings:
    values = {
        "database_url": "postgresql+asyncpg://localhost/test",
        "groq_api_key": "groq-key",
        "groq_default_model": "groq-model",
        "news_analysis_model": "groq-news-model",
        "local_llm_base_url": LOCAL,
        "local_llm_model": "qwen3.6:35b",
    }
    values.update(overrides)
    return Settings(**values)


def _answer(content: str) -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})


class Out(BaseModel):
    answer: str


def test_endpoints_put_groq_first_and_the_local_model_second():
    endpoints = chat_endpoints("groq-model", groq_timeout_seconds=20, config=_settings())
    assert [(e.provider, e.model) for e in endpoints] == [
        ("groq", "groq-model"),
        ("local", "qwen3.6:35b"),
    ]
    assert endpoints[1].url == f"{LOCAL}/chat/completions"
    assert endpoints[1].api_key is None


def test_force_local_skips_groq_even_with_a_key():
    config = _settings(llm_force_local=True)
    endpoints = chat_endpoints("groq-model", groq_timeout_seconds=20, config=config)
    assert [e.provider for e in endpoints] == ["local"]
    assert llm_configured(config)


def test_without_a_local_server_nothing_changes():
    config = _settings(local_llm_base_url=None)
    endpoints = chat_endpoints("groq-model", groq_timeout_seconds=20, config=config)
    assert [e.provider for e in endpoints] == ["groq"]
    assert not llm_configured(_settings(local_llm_base_url=None, groq_api_key=None))
    assert llm_configured(_settings(groq_api_key=None))


@pytest.mark.asyncio
async def test_explanation_client_falls_back_when_groq_is_rate_limited():
    calls: list[tuple[str, str, str | None]] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        calls.append((request.url.host, body["model"], request.headers.get("Authorization")))
        if request.url.host == "api.groq.com":
            return httpx.Response(429, json={"error": {"message": "rate limited"}})
        return _answer('{"answer":"from local"}')

    client = GroqStructuredLLMClient.from_settings(_settings())
    client.transport = httpx.MockTransport(handler)
    result = await client.generate_structured(
        system_prompt="s", user_prompt="u", output_model=Out
    )

    assert result.answer == "from local"
    assert [c[:2] for c in calls] == [("api.groq.com", "groq-model"), ("localhost", "qwen3.6:35b")]
    # The Groq key is never sent to the local server.
    assert calls[1][2] is None


@pytest.mark.asyncio
async def test_explanation_client_does_not_fall_back_on_a_bad_request():
    hosts: list[str] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        hosts.append(request.url.host)
        return httpx.Response(400, json={"error": {"message": "bad"}})

    client = GroqStructuredLLMClient.from_settings(_settings())
    client.transport = httpx.MockTransport(handler)
    with pytest.raises(StructuredLLMError, match="HTTP 400"):
        await client.generate_structured(system_prompt="s", user_prompt="u", output_model=Out)
    assert hosts == ["api.groq.com"]


@pytest.mark.asyncio
async def test_explanation_client_falls_back_when_groq_is_unreachable():
    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.groq.com":
            raise httpx.ConnectError("down", request=request)
        return _answer('{"answer":"ok"}')

    client = GroqStructuredLLMClient.from_settings(_settings())
    client.transport = httpx.MockTransport(handler)
    result = await client.generate_structured(system_prompt="s", user_prompt="u", output_model=Out)
    assert result.answer == "ok"


@pytest.mark.asyncio
async def test_force_local_never_calls_groq():
    hosts: list[str] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        hosts.append(request.url.host)
        return _answer('{"answer":"local only"}')

    client = GroqStructuredLLMClient.from_settings(_settings(llm_force_local=True))
    client.transport = httpx.MockTransport(handler)
    result = await client.generate_structured(system_prompt="s", user_prompt="u", output_model=Out)
    assert result.answer == "local only"
    assert hosts == ["localhost"]


def _analysis_json() -> str:
    from tests.news.unit.test_groq_client import valid_analysis_payload

    return json.dumps(valid_analysis_payload())


@pytest.mark.asyncio
async def test_news_analysis_hands_over_at_once_without_waiting_on_429():
    hosts: list[str] = []
    waits: list[float] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        hosts.append(request.url.host)
        if request.url.host == "api.groq.com":
            return httpx.Response(429, headers={"retry-after": "20"})
        return _answer(_analysis_json())

    async def fake_sleep(seconds: float) -> None:
        waits.append(seconds)

    client = GroqAnalysisClient.from_settings(_settings())
    client._transport = httpx.MockTransport(handler)
    client._sleep = fake_sleep
    await client.analyze(
        article_fields={"title_original": "t", "body_cleaned": "Revenue increased by 12%."},
        language="en",
        company_context=None,
        published_at=None,
    )

    assert hosts == ["api.groq.com", "localhost"]
    assert waits == []
    assert client.last_endpoint is not None and client.last_endpoint.provider == "local"


@pytest.mark.asyncio
async def test_news_analysis_errors_name_the_local_model_when_it_fails():
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500)

    client = GroqAnalysisClient.from_settings(_settings(llm_force_local=True))
    client._transport = httpx.MockTransport(handler)
    with pytest.raises(GroqAnalysisError, match="local model returned HTTP 500"):
        await client.analyze(
            article_fields={"title_original": "t"},
            language="en",
            company_context=None,
            published_at=None,
        )


def test_interview_extractor_falls_back_to_the_local_model():
    hosts: list[str] = []
    content = json.dumps({"investment_goal": "growth"})

    def handler(request: httpx.Request) -> httpx.Response:
        hosts.append(request.url.host)
        if request.url.host == "api.groq.com":
            return httpx.Response(503)
        return _answer(content)

    endpoints = chat_endpoints("groq-model", groq_timeout_seconds=30, config=_settings())
    extractor = build_default_extractor(endpoints=endpoints)
    assert isinstance(extractor, GroqArabicExtractor)
    extractor._client = httpx.Client(transport=httpx.MockTransport(handler))
    patch = extractor.extract("أريد تنمية أموالي", {"current_dimension": "investment_goal"})

    assert hosts == ["api.groq.com", "localhost"]
    assert patch.investment_goal is not None


def test_news_agent_uses_groq_with_the_local_model_as_fallback(monkeypatch):
    from langchain.agents.middleware import ModelFallbackMiddleware
    from langchain_groq import ChatGroq
    from langchain_openai import ChatOpenAI

    from app.agents.news_agent import agent as agent_module
    from app.core import config as config_module

    monkeypatch.setattr(config_module, "settings", _settings())
    primary, middleware = agent_module._build_chat_models("groq-model", "groq-key", ChatGroq)
    assert isinstance(primary, ChatGroq)
    assert primary.max_retries == 0
    assert len(middleware) == 1 and isinstance(middleware[0], ModelFallbackMiddleware)
    local = middleware[0].models[0]
    assert isinstance(local, ChatOpenAI)
    assert local.model_name == "qwen3.6:35b"
    assert local.openai_api_base == LOCAL

    monkeypatch.setattr(config_module, "settings", _settings(llm_force_local=True))
    primary, middleware = agent_module._build_chat_models("groq-model", "groq-key", ChatGroq)
    assert isinstance(primary, ChatOpenAI) and middleware == []

    monkeypatch.setattr(config_module, "settings", _settings(local_llm_base_url=None))
    primary, middleware = agent_module._build_chat_models("groq-model", "groq-key", ChatGroq)
    assert isinstance(primary, ChatGroq) and middleware == []


def test_feature_time_limits_stretch_to_cover_the_local_model():
    from app.core.llm_provider import call_time_budget

    groq_only = GroqStructuredLLMClient(api_key="k", model="m")
    assert call_time_budget(groq_only, 20.0) == 20.0
    with_fallback = GroqStructuredLLMClient.from_settings(_settings())
    assert call_time_budget(with_fallback, 20.0) == 20.0 + 180.0
    assert call_time_budget(object(), 15.0) == 15.0


def test_local_requests_turn_thinking_off_only_when_asked():
    from app.core.llm_provider import local_endpoint

    fast = local_endpoint(_settings(local_llm_think=False))
    assert fast.request({"messages": []}) == {
        "messages": [],
        "reasoning_effort": "none",
        "model": "qwen3.6:35b",
    }
    thinking = local_endpoint(_settings())
    assert "reasoning_effort" not in thinking.request({"messages": []})
    # Groq requests never carry the local-only field.
    groq = chat_endpoints("groq-model", groq_timeout_seconds=20, config=_settings())[0]
    assert groq.request({"messages": []}) == {"messages": [], "model": "groq-model"}


@pytest.mark.asyncio
async def test_interactive_falls_back_from_groq_to_gemini_on_rate_limit():
    calls: list[tuple[str, str]] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        calls.append((request.url.host, body["model"]))
        if request.url.host == "api.groq.com":
            return httpx.Response(429, json={"error": {"message": "rate limited"}})
        return _answer('{"answer":"from gemini fallback"}')

    config = _settings(
        gemini_api_key="gemini-key",
        gemini_model="gemini-3.5-flash-lite",
        local_llm_base_url=None,
    )
    client = GroqStructuredLLMClient.from_settings(config)
    client.transport = httpx.MockTransport(handler)
    result = await client.generate_structured(
        system_prompt="s", user_prompt="u", output_model=Out
    )

    assert result.answer == "from gemini fallback"
    assert calls == [
        ("api.groq.com", "groq-model"),
        ("generativelanguage.googleapis.com", "gemini-3.5-flash-lite"),
    ]


@pytest.mark.asyncio
async def test_news_analysis_prefers_gemini_with_groq_fallback():
    hosts: list[tuple[str, str]] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        hosts.append((request.url.host, body["model"]))
        if request.url.host == "generativelanguage.googleapis.com":
            return httpx.Response(503)
        return _answer(_analysis_json())

    config = _settings(
        gemini_api_key="gemini-key",
        gemini_news_model="gemini-3.5-flash",
        local_llm_base_url=None,
    )
    client = GroqAnalysisClient.from_settings(config)
    client._transport = httpx.MockTransport(handler)
    result = await client.analyze(
        article_fields={"title_original": "t", "body_cleaned": "Revenue increased by 12%."},
        language="en",
        company_context=None,
        published_at=None,
    )

    assert result.direction.value == "positive"
    assert hosts == [
        ("generativelanguage.googleapis.com", "gemini-3.5-flash"),
        ("api.groq.com", "groq-news-model"),
    ]


def test_news_agent_falls_back_from_groq_to_gemini(monkeypatch):
    from langchain.agents.middleware import ModelFallbackMiddleware
    from langchain_groq import ChatGroq
    from langchain_openai import ChatOpenAI

    from app.agents.news_agent import agent as agent_module
    from app.core import config as config_module

    monkeypatch.setattr(
        config_module,
        "settings",
        _settings(
            gemini_api_key="gemini-key",
            gemini_model="gemini-3.5-flash-lite",
            local_llm_base_url=None,
        ),
    )
    primary, middleware = agent_module._build_chat_models("groq-model", "groq-key", ChatGroq)
    assert isinstance(primary, ChatGroq)
    assert primary.max_retries == 0
    assert len(middleware) == 1 and isinstance(middleware[0], ModelFallbackMiddleware)
    fb = middleware[0].models[0]
    assert isinstance(fb, ChatOpenAI)
    assert fb.model_name == "gemini-3.5-flash-lite"


@pytest.mark.asyncio
async def test_interactive_four_provider_chain_fails_over_cleanly():
    calls: list[tuple[str, str]] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        calls.append((request.url.host, body["model"]))
        if request.url.host == "api.cerebras.ai":
            return httpx.Response(429, json={"error": {"message": "rpm limit"}})
        if request.url.host == "api.groq.com":
            return httpx.Response(429, json={"error": {"message": "tpm limit"}})
        if request.url.host == "generativelanguage.googleapis.com":
            return httpx.Response(503)
        assert body.get("chat_template_kwargs") == {"enable_thinking": False}
        return _answer('{"answer":"from nvidia nim"}')

    config = _settings(
        cerebras_api_key="cb-key",
        cerebras_model="gpt-oss-120b",
        nvidia_api_key="nv-key",
        nvidia_model="nvidia/nemotron-3.5-super-vl-120b-a12b",
        gemini_api_key="gm-key",
        gemini_model="gemini-3.5-flash-lite",
        local_llm_base_url=None,
    )
    client = GroqStructuredLLMClient.from_settings(config)
    client.transport = httpx.MockTransport(handler)
    result = await client.generate_structured(
        system_prompt="s", user_prompt="u", output_model=Out
    )

    assert result.answer == "from nvidia nim"
    assert calls == [
        ("api.cerebras.ai", "gpt-oss-120b"),
        ("api.groq.com", "groq-model"),
        ("generativelanguage.googleapis.com", "gemini-3.5-flash-lite"),
        ("integrate.api.nvidia.com", "nvidia/nemotron-3.5-super-vl-120b-a12b"),
    ]


@pytest.mark.asyncio
async def test_structured_client_fails_over_on_invalid_json_output():
    calls: list[str] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.host)
        if request.url.host == "api.cerebras.ai":
            return _answer('{"bad_key": "not matching schema"}')
        return _answer('```json\n{"answer": "recovered from groq"}\n```')

    config = _settings(
        cerebras_api_key="cb-key",
        cerebras_model="gpt-oss-120b",
        local_llm_base_url=None,
    )
    client = GroqStructuredLLMClient.from_settings(config)
    client.transport = httpx.MockTransport(handler)
    result = await client.generate_structured(
        system_prompt="s", user_prompt="u", output_model=Out
    )

    assert result.answer == "recovered from groq"
    assert calls == ["api.cerebras.ai", "api.groq.com"]


@pytest.mark.asyncio
async def test_news_analysis_four_provider_chain_survives_401_and_429():
    calls: list[tuple[str, str]] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        calls.append((request.url.host, body["model"]))
        if request.url.host == "generativelanguage.googleapis.com":
            return httpx.Response(401, json={"error": {"message": "invalid key"}})
        if request.url.host == "integrate.api.nvidia.com":
            return httpx.Response(503)
        return _answer(_analysis_json())

    config = _settings(
        cerebras_api_key="cb-key",
        cerebras_model="gpt-oss-120b",
        nvidia_api_key="nv-key",
        nvidia_news_model="nvidia/nemotron-3-ultra-550b-a55b",
        gemini_api_key="bad-gm-key",
        gemini_news_model="gemini-3.5-flash",
        local_llm_base_url=None,
    )
    client = GroqAnalysisClient.from_settings(config)
    client._transport = httpx.MockTransport(handler)
    result = await client.analyze(
        article_fields={"title_original": "t", "body_cleaned": "Revenue increased by 12%."},
        language="en",
        company_context=None,
        published_at=None,
    )

    assert result.direction.value == "positive"
    assert calls == [
        ("generativelanguage.googleapis.com", "gemini-3.5-flash"),
        ("integrate.api.nvidia.com", "nvidia/nemotron-3-ultra-550b-a55b"),
        ("api.cerebras.ai", "gpt-oss-120b"),
    ]


def test_news_agent_wires_four_provider_chain(monkeypatch):
    from langchain.agents.middleware import ModelFallbackMiddleware
    from langchain_groq import ChatGroq
    from langchain_openai import ChatOpenAI

    from app.agents.news_agent import agent as agent_module
    from app.core import config as config_module

    monkeypatch.setattr(
        config_module,
        "settings",
        _settings(
            cerebras_api_key="cb-key",
            cerebras_model="gpt-oss-120b",
            nvidia_api_key="nv-key",
            nvidia_model="nvidia/nemotron-3.5-super-vl-120b-a12b",
            gemini_api_key="gm-key",
            gemini_model="gemini-3.5-flash-lite",
            local_llm_base_url=None,
        ),
    )
    primary, middleware = agent_module._build_chat_models("openai/gpt-oss-120b", "groq-key", ChatGroq)
    assert isinstance(primary, ChatOpenAI)
    assert primary.model_name == "gpt-oss-120b"
    assert len(middleware) == 1 and isinstance(middleware[0], ModelFallbackMiddleware)
    fb_models = middleware[0].models
    assert len(fb_models) == 3
    assert isinstance(fb_models[0], ChatGroq) and fb_models[0].model_name == "openai/gpt-oss-120b"
    assert isinstance(fb_models[1], ChatOpenAI) and fb_models[1].model_name == "gemini-3.5-flash-lite"
    assert isinstance(fb_models[2], ChatOpenAI) and fb_models[2].model_name == "nvidia/nemotron-3.5-super-vl-120b-a12b"
