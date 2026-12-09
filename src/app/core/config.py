import os

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str

    @field_validator("database_url", mode="before")
    @classmethod
    def _normalize_async_database_url(cls, value: str) -> str:
        """Accept plain postgres:// / postgresql:// URLs (e.g. Railway) for asyncpg."""
        if not isinstance(value, str):
            return value
        cleaned = value.strip()
        if cleaned.startswith("postgres://"):
            return "postgresql+asyncpg://" + cleaned[len("postgres://") :]
        if cleaned.startswith("postgresql://"):
            return "postgresql+asyncpg://" + cleaned[len("postgresql://") :]
        return cleaned
    groq_api_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None
    cerebras_api_key: SecretStr | None = None
    nvidia_api_key: SecretStr | None = None
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_news_model: str = "gemini-3.5-flash-lite"
    cerebras_model: str = "gpt-oss-120b"
    nvidia_model: str = "nvidia/nemotron-3.5-super-vl-120b-a12b"
    nvidia_news_model: str = "nvidia/nemotron-3-ultra-550b-a55b"
    explanation_model: str | None = None
    groq_default_model: str = "openai/gpt-oss-120b"
    news_analysis_model: str | None = None
    news_agent_api_token: SecretStr | None = None
    news_agent_rate_limit_per_minute: int = 30
    explanation_rate_limit_per_minute: int = 30
    # Interview turns per user per minute (each turn may call the LLM).
    interview_rate_limit_per_minute: int = 20
    news_vector_store_path: str = "./data/chroma"
    news_vector_collection: str = "finmind_news"
    # Pending articles the scheduled news pipeline analyses per run.
    news_analysis_batch_limit: int = 100
    # Pacing pause between background news analyses to avoid bursting provider RPM limits.
    news_analysis_delay_seconds: float = 2.0

    # JWT Authentication. No default: the app refuses to start without a secret.
    jwt_secret_key: SecretStr | None = None
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 60
    # Accept the unauthenticated ``X-User-ID`` header as a user identity.
    # Local development only; never enable in a deployed environment.
    allow_x_user_id_header: bool = False
    # Local analysis option: include snapshots regardless of quality status.
    allow_non_valid_recommendation_data: bool = False

    # Google OAuth 2.0 (optional; enables "Continue with Google" sign-in)
    google_client_id: str | None = None
    google_client_secret: SecretStr | None = None
    google_redirect_uri: str | None = None

    # Investor Agent LLM extraction (optional). When ``ollama_base_url`` is unset
    # the interview uses the deterministic keyword extractor only.
    ollama_base_url: str | None = None
    investor_llm_model: str = "qwen3.5:4b"
    investor_llm_timeout_seconds: float = 180.0
    # Groq answers in seconds; a stuck call shouldn't hold an interview turn
    # for the 180 s sized for a local Ollama model.
    investor_groq_timeout_seconds: float = 30.0
    # Let reasoning models think before answering (slower, more accurate).
    investor_llm_think: bool = True
    # Ollama context window (tokens). Ollama's default can be huge and spill a
    # large model onto the CPU.
    investor_llm_num_ctx: int = 8192

    # Local OpenAI-compatible model server (e.g. Ollama: http://localhost:11434/v1).
    # When set, model calls fall back to it if Groq is rate limited, failing or
    # unreachable. LLM_FORCE_LOCAL skips Groq entirely (free local testing).
    local_llm_base_url: str | None = None
    local_llm_model: str = "qwen3.6:35b"
    local_llm_timeout_seconds: float = 180.0
    llm_force_local: bool = False
    # Let a local reasoning model (qwen3.x) think before answering. On by
    # default, like Groq's gpt-oss: with it off answers come about 3x faster
    # but miss grounding rules more often (the app then uses its safe fallback).
    local_llm_think: bool = True

    model_config = SettingsConfigDict(
        # FINMIND_ENV_FILE="" disables the .env file (the test suite does this
        # so a developer's real keys never reach tests).
        env_file=os.environ.get("FINMIND_ENV_FILE", ".env") or None,
        extra="ignore",
    )


settings = Settings()

if settings.groq_api_key and not os.environ.get("GROQ_API_KEY"):
    os.environ["GROQ_API_KEY"] = settings.groq_api_key.get_secret_value()

