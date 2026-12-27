from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ROOT_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    app_name: str = Field(default="Flora", alias="APP_NAME")
    app_env: Literal["development", "staging", "production"] = Field(
        default="development", alias="APP_ENV"
    )
    host: str = Field(default="127.0.0.1", alias="HOST")
    port: int = Field(default=8000, ge=1, le=65535, alias="PORT")

    flora_auth_token: str = Field(default="", alias="FLORA_AUTH_TOKEN")
    allowed_origins_raw: str = Field(
        default="http://localhost:5173,http://127.0.0.1:5173",
        alias="ALLOWED_ORIGINS",
    )
    rate_limit_per_minute: int = Field(
        default=30, ge=1, le=600, alias="RATE_LIMIT_PER_MINUTE"
    )

    llm_provider: Literal["mock", "gemini", "openai_compatible", "ollama"] = Field(
        default="mock", alias="LLM_PROVIDER"
    )
    llm_api_key: str = Field(default="", alias="LLM_API_KEY")
    llm_model: str = Field(default="", alias="LLM_MODEL")
    llm_base_url: str = Field(default="", alias="LLM_BASE_URL")
    llm_timeout_seconds: float = Field(
        default=30.0, ge=5.0, le=120.0, alias="LLM_TIMEOUT_SECONDS"
    )

    enable_system_commands: bool = Field(
        default=False, alias="ENABLE_SYSTEM_COMMANDS"
    )

    @property
    def allowed_origins(self) -> list[str]:
        origins = [
            item.strip()
            for item in self.allowed_origins_raw.split(",")
            if item.strip()
        ]
        # Never allow wildcard origins in CORS policy
        return [origin for origin in origins if origin != "*"]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


def get_active_settings_from_state(app_state) -> Settings:
    return app_state.settings
