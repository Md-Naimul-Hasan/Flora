import asyncio
import io
import re
import wave

import httpx

from app.voice.base import (
    BaseTTSProvider,
    SpeechLanguage,
    TTSResult,
    VoiceError,
    detect_speech_language,
    sanitize_text_for_tts,
)

VOICE_ID_PATTERN = re.compile(r"^[a-zA-Z0-9_-]{3,80}$")
MODEL_ID_PATTERN = re.compile(r"^[a-zA-Z0-9._:/-]{1,120}$")
RATE_PATTERN = re.compile(r"^[+-]\d{1,3}%$")
PITCH_PATTERN = re.compile(r"^[+-]\d{1,3}Hz$")
MAX_TTS_AUDIO_BYTES = 5 * 1024 * 1024


def _validate_pattern(value: str, pattern: re.Pattern[str], label: str) -> str:
    cleaned = value.strip()
    if not pattern.match(cleaned):
        raise VoiceError(f"Invalid {label} configuration.", status_code=400)
    return cleaned


def _validate_base_url(base_url: str) -> str:
    cleaned = base_url.strip().rstrip("/")
    if not (cleaned.startswith("https://") or cleaned.startswith("http://")):
        raise VoiceError(
            "TTS_BASE_URL must start with https:// or http://.", status_code=400
        )
    return cleaned


def _prepare_tts_input(text: str, language: SpeechLanguage | None):
    cleaned = sanitize_text_for_tts(text)
    if not cleaned:
        raise VoiceError("No speakable text provided.", status_code=400)
    lang = language or detect_speech_language(cleaned)
    return cleaned, lang


async def _read_bounded_audio(response: httpx.Response) -> bytes:
    ct = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if ct and not (ct.startswith("audio/") or ct == "application/octet-stream"):
        raise VoiceError("TTS provider returned a non-audio response.")

    buffer = bytearray()
    async for chunk in response.aiter_bytes():
        if len(buffer) + len(chunk) > MAX_TTS_AUDIO_BYTES:
            raise VoiceError("Synthesized audio exceeded size limit.")
        buffer.extend(chunk)
    if not buffer:
        raise VoiceError("TTS provider returned empty audio.")
    return bytes(buffer)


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
        _, lang = _prepare_tts_input(text, language)
        voice = self._voice_bn if lang == "bn" else self._voice_en
        return TTSResult(
            audio_bytes=_build_silent_wav(),
            media_type="audio/wav",
            provider=self.provider_name,
            voice=voice,
            language=lang,
        )


class EdgeTTSProvider(BaseTTSProvider):
    """Free neural TTS adapter using edge-tts."""

    provider_name = "edge"

    def __init__(
        self, voice_en: str, voice_bn: str, rate: str, pitch: str, timeout_seconds: float
    ) -> None:
        self._voice_en = _validate_pattern(voice_en, VOICE_ID_PATTERN, "TTS_VOICE_EN")
        self._voice_bn = _validate_pattern(voice_bn, VOICE_ID_PATTERN, "TTS_VOICE_BN")
        self._rate = _validate_pattern(rate, RATE_PATTERN, "TTS_RATE")
        self._pitch = _validate_pattern(pitch, PITCH_PATTERN, "TTS_PITCH")
        self._timeout = timeout_seconds

    async def synthesize(
        self, text: str, language: SpeechLanguage | None = None
    ) -> TTSResult:
        cleaned, lang = _prepare_tts_input(text, language)
        try:
            import edge_tts
        except ImportError as exc:
            raise VoiceError(
                "edge-tts is not installed. Run pip install -r backend/requirements.txt.",
                status_code=500,
            ) from exc

        voice = self._voice_bn if lang == "bn" else self._voice_en

        async def _stream_audio() -> bytes:
            comm = edge_tts.Communicate(
                text=cleaned, voice=voice, rate=self._rate, pitch=self._pitch
            )
            buffer = bytearray()
            async for chunk in comm.stream():
                if chunk.get("type") == "audio":
                    data = chunk.get("data", b"")
                    if len(buffer) + len(data) > MAX_TTS_AUDIO_BYTES:
                        raise VoiceError("Synthesized audio exceeded size limit.")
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
        return TTSResult(audio_bytes, "audio/mpeg", self.provider_name, voice, lang)


class ElevenLabsTTSProvider(BaseTTSProvider):
    """Cloud neural TTS adapter using the ElevenLabs REST API."""

    provider_name = "elevenlabs"

    def __init__(
        self,
        api_key: str,
        model: str,
        voice_en: str,
        voice_bn: str,
        timeout_seconds: float,
        base_url: str = "",
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if not api_key.strip():
            raise VoiceError(
                "TTS_API_KEY is required when TTS_PROVIDER=elevenlabs.", status_code=400
            )
        self._api_key = api_key.strip()
        self._model = _validate_pattern(model, MODEL_ID_PATTERN, "TTS_MODEL")
        self._voice_en = _validate_pattern(voice_en, VOICE_ID_PATTERN, "TTS_VOICE_EN")
        self._voice_bn = (
            _validate_pattern(voice_bn, VOICE_ID_PATTERN, "TTS_VOICE_BN")
            if voice_bn.strip()
            else self._voice_en
        )
        self._base_url = _validate_base_url(base_url or "https://api.elevenlabs.io")
        self._timeout = timeout_seconds
        self._transport = transport

    async def synthesize(
        self, text: str, language: SpeechLanguage | None = None
    ) -> TTSResult:
        cleaned, lang = _prepare_tts_input(text, language)
        voice = self._voice_bn if lang == "bn" else self._voice_en
        url = f"{self._base_url}/v1/text-to-speech/{voice}"
        headers = {
            "xi-api-key": self._api_key,
            "Accept": "audio/mpeg",
            "Content-Type": "application/json",
        }
        payload = {"text": cleaned, "model_id": self._model}
        try:
            async with httpx.AsyncClient(
                timeout=self._timeout, follow_redirects=False, transport=self._transport
            ) as client:
                async with client.stream("POST", url, headers=headers, json=payload) as resp:
                    if resp.status_code >= 400:
                        raise VoiceError(
                            f"ElevenLabs returned HTTP {resp.status_code}. Check key, model, and voice ID."
                        )
                    audio_bytes = await _read_bounded_audio(resp)
        except VoiceError:
            raise
        except (httpx.HTTPError, ValueError) as exc:
            raise VoiceError("Failed to synthesize speech via ElevenLabs.") from exc
        return TTSResult(audio_bytes, "audio/mpeg", self.provider_name, voice, lang)


class OpenAICompatibleTTSProvider(BaseTTSProvider):
    """TTS adapter for OpenAI /audio/speech and compatible local servers."""

    provider_name = "openai_compatible"

    def __init__(
        self,
        api_key: str,
        model: str,
        base_url: str,
        voice_en: str,
        voice_bn: str,
        timeout_seconds: float,
        speed: float = 1.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if not api_key.strip():
            raise VoiceError(
                "TTS_API_KEY is required when TTS_PROVIDER=openai_compatible.",
                status_code=400,
            )
        if not (0.25 <= speed <= 4.0):
            raise VoiceError("TTS_SPEED must be between 0.25 and 4.0.", status_code=400)
        self._api_key = api_key.strip()
        self._model = _validate_pattern(model, MODEL_ID_PATTERN, "TTS_MODEL")
        self._base_url = _validate_base_url(base_url)
        self._voice_en = _validate_pattern(voice_en, VOICE_ID_PATTERN, "TTS_VOICE_EN")
        self._voice_bn = (
            _validate_pattern(voice_bn, VOICE_ID_PATTERN, "TTS_VOICE_BN")
            if voice_bn.strip()
            else self._voice_en
        )
        self._timeout = timeout_seconds
        self._speed = speed
        self._transport = transport

    async def synthesize(
        self, text: str, language: SpeechLanguage | None = None
    ) -> TTSResult:
        cleaned, lang = _prepare_tts_input(text, language)
        voice = self._voice_bn if lang == "bn" else self._voice_en
        url = f"{self._base_url}/audio/speech"
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        payload: dict[str, str | float] = {
            "model": self._model,
            "voice": voice,
            "input": cleaned,
            "response_format": "mp3",
        }
        if abs(self._speed - 1.0) > 1e-6:
            payload["speed"] = self._speed
        try:
            async with httpx.AsyncClient(
                timeout=self._timeout, follow_redirects=False, transport=self._transport
            ) as client:
                async with client.stream("POST", url, headers=headers, json=payload) as resp:
                    if resp.status_code >= 400:
                        raise VoiceError(
                            f"TTS provider returned HTTP {resp.status_code}. Check base URL, model, voice, and key."
                        )
                    audio_bytes = await _read_bounded_audio(resp)
        except VoiceError:
            raise
        except (httpx.HTTPError, ValueError) as exc:
            raise VoiceError("Failed to synthesize speech via TTS provider.") from exc
        return TTSResult(audio_bytes, "audio/mpeg", self.provider_name, voice, lang)
