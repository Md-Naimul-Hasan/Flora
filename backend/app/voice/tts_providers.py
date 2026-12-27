import asyncio
import io
import re
import wave

from app.voice.base import (
    BaseTTSProvider,
    SpeechLanguage,
    TTSResult,
    VoiceError,
    detect_speech_language,
    sanitize_text_for_tts,
)

VOICE_ID_PATTERN = re.compile(r"^[a-zA-Z0-9_-]{3,80}$")
RATE_PATTERN = re.compile(r"^[+-]\d{1,3}%$")
PITCH_PATTERN = re.compile(r"^[+-]\d{1,3}Hz$")
MAX_TTS_AUDIO_BYTES = 5 * 1024 * 1024


def _validate_pattern(value: str, pattern: re.Pattern[str], label: str) -> str:
    cleaned = value.strip()
    if not pattern.match(cleaned):
        raise VoiceError(f"Invalid {label} configuration.", status_code=400)
    return cleaned


def _build_silent_wav() -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        wav.writeframes(b"\x00\x00" * 1600)
    return buf.getvalue()


class MockTTSProvider(BaseTTSProvider):
    provider_name = "mock"

    def __init__(self, voice_en: str, voice_bn: str) -> None:
        self._voice_en = voice_en
        self._voice_bn = voice_bn

    async def synthesize(
        self, text: str, language: SpeechLanguage | None = None
    ) -> TTSResult:
        cleaned = sanitize_text_for_tts(text)
        if not cleaned:
            raise VoiceError("No speakable text provided.", status_code=400)
        lang = language or detect_speech_language(cleaned)
        voice = self._voice_bn if lang == "bn" else self._voice_en
        return TTSResult(
            audio_bytes=_build_silent_wav(),
            media_type="audio/wav",
            provider=self.provider_name,
            voice=voice,
            language=lang,
        )


class EdgeTTSProvider(BaseTTSProvider):
    """Free neural TTS adapter using edge-tts (great for dev; swappable later)."""

    provider_name = "edge"

    def __init__(
        self,
        voice_en: str,
        voice_bn: str,
        rate: str,
        pitch: str,
        timeout_seconds: float,
    ) -> None:
        self._voice_en = _validate_pattern(voice_en, VOICE_ID_PATTERN, "TTS_VOICE_EN")
        self._voice_bn = _validate_pattern(voice_bn, VOICE_ID_PATTERN, "TTS_VOICE_BN")
        self._rate = _validate_pattern(rate, RATE_PATTERN, "TTS_RATE")
        self._pitch = _validate_pattern(pitch, PITCH_PATTERN, "TTS_PITCH")
        self._timeout = timeout_seconds

    async def synthesize(
        self, text: str, language: SpeechLanguage | None = None
    ) -> TTSResult:
        cleaned = sanitize_text_for_tts(text)
        if not cleaned:
            raise VoiceError("No speakable text provided.", status_code=400)

        try:
            import edge_tts
        except ImportError as exc:
            raise VoiceError(
                "edge-tts is not installed. Run pip install -r backend/requirements.txt.",
                status_code=500,
            ) from exc

        lang = language or detect_speech_language(cleaned)
        voice = self._voice_bn if lang == "bn" else self._voice_en

        async def _stream_audio() -> bytes:
            communicate = edge_tts.Communicate(
                text=cleaned,
                voice=voice,
                rate=self._rate,
                pitch=self._pitch,
            )
            buffer = bytearray()
            async for chunk in communicate.stream():
                if chunk.get("type") == "audio":
                    data = chunk.get("data", b"")
                    if len(buffer) + len(data) > MAX_TTS_AUDIO_BYTES:
                        raise VoiceError(
                            "Synthesized audio exceeded size limit.",
                            status_code=502,
                        )
                    buffer.extend(data)
            return bytes(buffer)

        try:
            audio_bytes = await asyncio.wait_for(_stream_audio(), timeout=self._timeout)
        except TimeoutError as exc:
            raise VoiceError("TTS synthesis timed out.", status_code=504) from exc
        except VoiceError:
            raise
        except Exception as exc:
            raise VoiceError(
                "Failed to synthesize speech via Edge-TTS. Check internet and voice ID."
            ) from exc

        if not audio_bytes:
            raise VoiceError("TTS provider returned empty audio.")

        return TTSResult(
            audio_bytes=audio_bytes,
            media_type="audio/mpeg",
            provider=self.provider_name,
            voice=voice,
            language=lang,
        )
