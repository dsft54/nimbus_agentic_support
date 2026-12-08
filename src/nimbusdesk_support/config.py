from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    auth_tokens: dict[str, str] = Field(default_factory=dict)
    database_url: str = (
        "postgresql+asyncpg://nimbusdesk:nimbusdesk_local_only"
        "@localhost:15432/nimbusdesk"
    )
    otlp_endpoint: str = "http://localhost:4318"
    llm_base_url: str = "http://localhost:8001/v1"
    domain_service_url: str = "http://localhost:8002"
    database_connect_timeout_seconds: float = 2.0
    database_health_timeout_seconds: float = 2.0
    domain_request_timeout_seconds: float = 10.0
    llm_timeout_seconds: float = 60.0
    enable_test_faults: bool = False
    otel_enabled: bool = False
    llm_model: str = "qwen2.5-7b-instruct"
    llm_api_key: str = "local-only"
    llm_temperature: float = 0.0
    llm_max_output_tokens: int = 512
    llm_max_retries: int = 2
    llm_retry_base_seconds: float = 0.1
    llm_retry_max_seconds: float = 1.0
    chat_request_timeout_seconds: float = 180.0


@lru_cache
def get_settings() -> Settings:
    return Settings()
