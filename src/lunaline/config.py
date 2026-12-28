"""Application configuration loaded from environment variables."""

from functools import lru_cache
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed runtime configuration for Luna Line Phases 1-3."""

    app_name: str = "Luna Line"
    app_env: Literal["development", "test", "production"] = "development"
    telephony_provider: Literal["mock"] = "mock"
    business_timezone: str = "Asia/Kolkata"
    business_hours_start: int = 9
    business_hours_end: int = 18

    database_url: str = "postgresql+psycopg://lunaline:lunaline@localhost:5432/lunaline"
    test_database_url: str = "postgresql+psycopg://lunaline:lunaline@localhost:5432/lunaline_test"

    mongo_uri: str = "mongodb://localhost:27017"
    mongo_db_name: str = "lunaline"
    test_mongo_db_name: str = "lunaline_test"
    mongo_server_selection_timeout_ms: int = 1500

    llm_provider: Literal["fake", "openai_compatible"] = "fake"
    llm_model: str = "gpt-4o-mini"
    llm_api_key: SecretStr | None = None
    llm_base_url: str | None = None
    llm_timeout_seconds: float = 15.0

    langsmith_tracing: bool = False
    langsmith_endpoint: str = "https://api.smith.langchain.com"
    langsmith_api_key: SecretStr | None = None
    langsmith_project: str = "lunaline-evaluation"
    langsmith_hide_inputs: bool = False
    langsmith_hide_outputs: bool = False

    rag_min_confidence: float = 0.22
    max_dtmf_retries: int = 2
    max_detail_clarifications: int = 3
    cors_allowed_origins: list[str] = [
        "http://127.0.0.1:5173",
        "http://localhost:5173",
        "http://127.0.0.1:4173",
        "http://localhost:4173",
    ]

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached runtime settings."""
    return Settings()
