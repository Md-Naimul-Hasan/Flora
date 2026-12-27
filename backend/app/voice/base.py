import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Literal

SpeechLanguage = Literal["bn", "en"]


class VoiceError(Exception):
    """Safe, user-facing error raised by voice providers."""

    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class TTSResult:
    audio_bytes: bytes
    media_type: str
    provider: str
    voice: str
    language: SpeechLanguage


@dataclass(frozen=True)
class STTResult:
    text: str
    provider: str
    language: str


def detect_speech_language(text: str) -> SpeechLanguage:
    if any("\u0980" <= ch <= "\u09ff" for ch in text):
        return "bn"
    return "en"


def sanitize_text_for_tts(text: str) -> str:
    cleaned = re.sub(r"```.*?```", " code snippet ", text, flags=re.DOTALL)
    cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", cleaned)
    cleaned = re.sub(r"https?://\S+", " link ", cleaned)
    cleaned = re.sub(r"[*_`#>~|]", " ", cleaned)
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


class BaseTTSProvider(ABC):
    provider_name: str

    @abstractmethod
    async def synthesize(
        self, text: str, language: SpeechLanguage | None = None
    ) -> TTSResult:
        raise NotImplementedError


class BaseSTTProvider(ABC):
    provider_name: str

    @abstractmethod
    async def transcribe(
        self,
        audio_bytes: bytes,
        content_type: str,
        language: SpeechLanguage | None = None,
    ) -> STTResult:
        raise NotImplementedError
