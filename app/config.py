"""Application settings, read from environment variables (or a local .env file)."""

from functools import lru_cache

from pydantic import ValidationInfo, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str | None = None

    neo4j_uri: str | None = None
    neo4j_username: str | None = None
    neo4j_password: str | None = None
    neo4j_database: str = "neo4j"

    groq_api_key: str | None = None
    llm_model: str = "openai/gpt-oss-120b"
    llm_base_url: str = "https://api.groq.com/openai/v1"
    # Speech to text for the dictation of site notes (same API key and base URL).
    stt_model: str = "whisper-large-v3-turbo"
    transcription_limit_per_client: int = 10

    # Shared secret expected by POST /api/keepalive (also a GitHub Actions secret).
    keepalive_token: str | None = None

    # Protect the LLM quota: questions per minute, per client and for the whole service.
    ask_limit_per_client: int = 5
    ask_limit_global: int = 15

    # Bruno's single account (#37). Without all three, nobody can log in (fail closed).
    app_user: str | None = None
    app_password_hash: str | None = None  # from: python -m scripts.hash_password
    session_secret: str | None = None
    # Secure cookies need HTTPS; set to false only for local runs on plain http.
    session_cookie_secure: bool = True
    login_limit_per_client: int = 5

    # An empty line such as "LLM_MODEL=" in .env must mean "use the default", not "".
    @field_validator("llm_model", "llm_base_url", "stt_model", "keepalive_token", "groq_api_key", "app_user",
                     "app_password_hash", "session_secret", mode="before")
    @classmethod
    def _blank_is_default(cls, value: object, info: ValidationInfo) -> object:
        if isinstance(value, str) and not value.strip():
            return cls.model_fields[info.field_name].default
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
