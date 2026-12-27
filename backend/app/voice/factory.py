from app.core.config import Settings
from app.voice.base import BaseSTTProvider, BaseTTSProvider, VoiceError
from app.voice.stt_providers import (
    BrowserHandledSTTProvider,
    MockSTTProvider,
    OpenAICompatibleSTTProvider,
)
from app.voice.tts_providers import (
    EdgeTTSProvider,
    ElevenLabsTTSProvider,
    MockTTSProvider,
    OpenAICompatibleTTSProvider,
)


def create_tts_provider(settings: Settings) -> BaseTTSProvider:
    if settings.tts_provider == "mock":
        return MockTTSProvider(
            voice_en=settings.tts_voice_en,
            voice_bn=settings.tts_voice_bn,
        )
    if settings.tts_provider == "edge":
        return EdgeTTSProvider(
            voice_en=settings.tts_voice_en,
            voice_bn=settings.tts_voice_bn,
            rate=settings.tts_rate,
            pitch=settings.tts_pitch,
            timeout_seconds=settings.voice_timeout_seconds,
        )
    if settings.tts_provider == "elevenlabs":
        return ElevenLabsTTSProvider(
            api_key=settings.tts_api_key,
            model=settings.tts_model,
            voice_en=settings.tts_voice_en,
            voice_bn=settings.tts_voice_bn,
            timeout_seconds=settings.voice_timeout_seconds,
            base_url=settings.tts_base_url,
        )
    if settings.tts_provider == "openai_compatible":
        return OpenAICompatibleTTSProvider(
            api_key=settings.tts_api_key,
            model=settings.tts_model,
            base_url=settings.tts_base_url,
            voice_en=settings.tts_voice_en,
            voice_bn=settings.tts_voice_bn,
            timeout_seconds=settings.voice_timeout_seconds,
            speed=settings.tts_speed,
        )
    raise VoiceError("Unsupported TTS_PROVIDER configured.", status_code=400)


def create_stt_provider(settings: Settings) -> BaseSTTProvider:
    if settings.stt_provider == "mock":
        return MockSTTProvider()
    if settings.stt_provider == "browser":
        return BrowserHandledSTTProvider()
    if settings.stt_provider == "openai_compatible":
        return OpenAICompatibleSTTProvider(
            api_key=settings.stt_api_key,
            model=settings.stt_model,
            base_url=settings.stt_base_url,
            timeout_seconds=settings.voice_timeout_seconds,
        )
    raise VoiceError("Unsupported STT_PROVIDER configured.", status_code=400)
