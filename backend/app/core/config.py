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

    session_ttl_minutes: int = Field(
        default=360, ge=1, le=10080, alias="SESSION_TTL_MINUTES"
    )
    session_max_active: int = Field(
        default=25, ge=1, le=200, alias="SESSION_MAX_ACTIVE"
    )
    pair_rate_limit_per_minute: int = Field(
        default=10, ge=1, le=60, alias="PAIR_RATE_LIMIT_PER_MINUTE"
    )
    allow_static_token_auth: bool = Field(
        default=True, alias="ALLOW_STATIC_TOKEN_AUTH"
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

    stt_provider: Literal["mock", "browser", "openai_compatible"] = Field(
        default="browser", alias="STT_PROVIDER"
    )
    stt_api_key: str = Field(default="", alias="STT_API_KEY")
    stt_model: str = Field(default="", alias="STT_MODEL")
    stt_base_url: str = Field(default="", alias="STT_BASE_URL")
    stt_max_audio_bytes: int = Field(
        default=5 * 1024 * 1024,
        ge=1024,
        le=15 * 1024 * 1024,
        alias="STT_MAX_AUDIO_BYTES",
    )

    tts_provider: Literal["mock", "edge", "elevenlabs", "openai_compatible"] = Field(
        default="edge", alias="TTS_PROVIDER"
    )
    tts_voice_en: str = Field(default="en-US-AriaNeural", alias="TTS_VOICE_EN")
    tts_voice_bn: str = Field(default="bn-BD-NabanitaNeural", alias="TTS_VOICE_BN")
    tts_rate: str = Field(default="+0%", alias="TTS_RATE")
    tts_pitch: str = Field(default="+2Hz", alias="TTS_PITCH")
    tts_api_key: str = Field(default="", alias="TTS_API_KEY")
    tts_model: str = Field(default="", alias="TTS_MODEL")
    tts_base_url: str = Field(default="", alias="TTS_BASE_URL")
    tts_speed: float = Field(default=1.0, ge=0.25, le=4.0, alias="TTS_SPEED")
    tts_max_chars: int = Field(default=1200, ge=50, le=4000, alias="TTS_MAX_CHARS")
    voice_timeout_seconds: float = Field(
        default=25.0, ge=5.0, le=60.0, alias="VOICE_TIMEOUT_SECONDS"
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
        return [origin for origin in origins if origin != "*"]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()


def get_active_settings_from_state(app_state) -> Settings:
    return app_state.settings
