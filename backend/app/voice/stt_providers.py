import httpx

from app.voice.base import BaseSTTProvider, SpeechLanguage, STTResult, VoiceError

AUDIO_MIME_TO_EXT: dict[str, str] = {
    "audio/webm": ".webm",
    "audio/wav": ".wav",
    "audio/x-wav": ".wav",
    "audio/mpeg": ".mp3",
    "audio/mp3": ".mp3",
    "audio/mp4": ".m4a",
    "audio/m4a": ".m4a",
    "audio/x-m4a": ".m4a",
    "audio/ogg": ".ogg",
    "audio/flac": ".flac",
}


def normalize_audio_mime(content_type: str | None) -> str:
    if not content_type:
        return ""
    return content_type.split(";", 1)[0].strip().lower()


class MockSTTProvider(BaseSTTProvider):
    provider_name = "mock"

    async def transcribe(
        self,
        audio_bytes: bytes,
        content_type: str,
        language: SpeechLanguage | None = None,
    ) -> STTResult:
        if language == "bn":
            return STTResult(
                text="হ্যালো ফ্লোরা, কেমন আছো?",
                provider=self.provider_name,
                language="bn",
            )
        return STTResult(
            text="Hi Flora, how are you today?",
            provider=self.provider_name,
            language="en",
        )


class BrowserHandledSTTProvider(BaseSTTProvider):
    provider_name = "browser"

    async def transcribe(
        self,
        audio_bytes: bytes,
        content_type: str,
        language: SpeechLanguage | None = None,
    ) -> STTResult:
        raise VoiceError(
            "Server STT is disabled when STT_PROVIDER=browser. "
            "Use browser speech recognition or switch STT_PROVIDER to mock or openai_compatible.",
            status_code=400,
        )


class OpenAICompatibleSTTProvider(BaseSTTProvider):
    provider_name = "openai_compatible"

    def __init__(
        self,
        api_key: str,
        model: str,
        base_url: str,
        timeout_seconds: float,
    ) -> None:
        if not api_key.strip():
            raise VoiceError(
                "STT_API_KEY is required when STT_PROVIDER=openai_compatible.",
                status_code=400,
            )
        if not model.strip():
            raise VoiceError(
                "STT_MODEL is required when STT_PROVIDER=openai_compatible.",
                status_code=400,
            )
        cleaned_url = base_url.strip().rstrip("/")
        if not (
            cleaned_url.startswith("https://") or cleaned_url.startswith("http://")
        ):
            raise VoiceError(
                "STT_BASE_URL must start with https:// or http://.",
                status_code=400,
            )
        self._api_key = api_key.strip()
        self._model = model.strip()
        self._base_url = cleaned_url
        self._timeout = timeout_seconds

    async def transcribe(
        self,
        audio_bytes: bytes,
        content_type: str,
        language: SpeechLanguage | None = None,
    ) -> STTResult:
        mime = normalize_audio_mime(content_type)
        ext = AUDIO_MIME_TO_EXT.get(mime)
        if not ext:
            raise VoiceError("Unsupported audio MIME type.", status_code=415)

        url = f"{self._base_url}/audio/transcriptions"
        headers = {"Authorization": f"Bearer {self._api_key}"}
        # Hardcoded safe filename avoids path traversal or header injection.
        files = {"file": (f"flora-input{ext}", audio_bytes, mime)}
        data: dict[str, str] = {"model": self._model}
        if language:
            data["language"] = language

        try:
            async with httpx.AsyncClient(
                timeout=self._timeout, follow_redirects=False
            ) as client:
                response = await client.post(
                    url, headers=headers, files=files, data=data
                )
            if response.status_code >= 400:
                raise VoiceError(
                    f"STT provider returned HTTP {response.status_code}. Check base URL, model, and key."
                )
            payload = response.json()
            text = str(payload.get("text", "")).strip()
            if not text:
                raise VoiceError("STT provider returned an empty transcript.")
            return STTResult(
                text=text,
                provider=self.provider_name,
                language=language or "auto",
            )
        except VoiceError:
            raise
        except (httpx.HTTPError, ValueError) as exc:
            raise VoiceError("Failed to transcribe audio via STT provider.") from exc
