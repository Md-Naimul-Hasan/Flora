import base64
from typing import Literal

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Response,
    UploadFile,
    status,
)
from pydantic import BaseModel, Field, field_validator

from app.core.config import Settings
from app.core.persona import build_system_prompt
from app.core.rate_limit import enforce_rate_limit, get_request_settings
from app.core.security import verify_bearer_token
from app.llm.base import LLMMessage, LLMProviderError
from app.llm.factory import create_llm_provider
from app.voice.base import SpeechLanguage, VoiceError
from app.voice.factory import create_stt_provider, create_tts_provider
from app.voice.stt_providers import AUDIO_MIME_TO_EXT, normalize_audio_mime

voice_router = APIRouter(
    prefix="/api/v1/voice",
    tags=["voice"],
    dependencies=[Depends(enforce_rate_limit), Depends(verify_bearer_token)],
)

LanguageOption = Literal["auto", "bn", "en"]


class TTSRequest(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    language: LanguageOption = "auto"

    @field_validator("text")
    @classmethod
    def strip_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Text cannot be blank.")
        return cleaned


class STTResponse(BaseModel):
    text: str
    provider: str
    language: str


class VoiceConfigResponse(BaseModel):
    stt_provider: str
    tts_provider: str
    tts_voice_en: str
    tts_voice_bn: str
    max_audio_bytes: int
    max_tts_chars: int
    supported_audio_types: list[str]


class TalkResponse(BaseModel):
    transcript: str
    reply: str
    language: str
    stt_provider: str
    llm_provider: str
    llm_model: str
    tts_provider: str
    tts_voice: str
    audio_media_type: str
    audio_base64: str


def _resolve_language(lang: LanguageOption) -> SpeechLanguage | None:
    return None if lang == "auto" else lang


async def _read_validated_audio(
    upload: UploadFile, max_bytes: int
) -> tuple[bytes, str]:
    mime = normalize_audio_mime(upload.content_type)
    if mime not in AUDIO_MIME_TO_EXT:
        raise HTTPException(
            status_code=415,
            detail="Unsupported audio format. Use webm, wav, mp3, m4a, ogg, or flac.",
        )

    chunks: list[bytes] = []
    total = 0
    try:
        while True:
            chunk = await upload.read(64 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                raise HTTPException(
                    status_code=413,
                    detail=f"Audio file exceeds the maximum limit of {max_bytes} bytes.",
                )
            chunks.append(chunk)
    finally:
        await upload.close()

    data = b"".join(chunks)
    if not data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded audio file is empty.",
        )
    return data, mime


@voice_router.get("/config", response_model=VoiceConfigResponse)
async def get_voice_config(
    settings: Settings = Depends(get_request_settings),
) -> VoiceConfigResponse:
    return VoiceConfigResponse(
        stt_provider=settings.stt_provider,
        tts_provider=settings.tts_provider,
        tts_voice_en=settings.tts_voice_en,
        tts_voice_bn=settings.tts_voice_bn,
        max_audio_bytes=settings.stt_max_audio_bytes,
        max_tts_chars=settings.tts_max_chars,
        supported_audio_types=sorted(AUDIO_MIME_TO_EXT.keys()),
    )


@voice_router.post("/tts")
async def synthesize_speech(
    payload: TTSRequest,
    settings: Settings = Depends(get_request_settings),
) -> Response:
    if len(payload.text) > settings.tts_max_chars:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Text exceeds max TTS length of {settings.tts_max_chars} characters.",
        )

    try:
        provider = create_tts_provider(settings)
        result = await provider.synthesize(
            text=payload.text,
            language=_resolve_language(payload.language),
        )
    except VoiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    return Response(
        content=result.audio_bytes,
        media_type=result.media_type,
        headers={
            "X-Flora-Voice": result.voice,
            "X-Flora-Language": result.language,
            "X-Flora-Voice-Provider": result.provider,
            "Content-Disposition": "inline",
        },
    )


@voice_router.post("/stt", response_model=STTResponse)
async def transcribe_speech(
    audio: UploadFile = File(...),
    language: LanguageOption = Form(default="auto"),
    settings: Settings = Depends(get_request_settings),
) -> STTResponse:
    audio_bytes, mime = await _read_validated_audio(audio, settings.stt_max_audio_bytes)
    try:
        provider = create_stt_provider(settings)
        result = await provider.transcribe(
            audio_bytes=audio_bytes,
            content_type=mime,
            language=_resolve_language(language),
        )
    except VoiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    return STTResponse(
        text=result.text,
        provider=result.provider,
        language=result.language,
    )


@voice_router.post("/talk", response_model=TalkResponse)
async def voice_to_voice_talk(
    audio: UploadFile = File(...),
    language: LanguageOption = Form(default="auto"),
    user_name: str | None = Form(default=None),
    settings: Settings = Depends(get_request_settings),
) -> TalkResponse:
    audio_bytes, mime = await _read_validated_audio(audio, settings.stt_max_audio_bytes)
    resolved_lang = _resolve_language(language)

    try:
        stt = create_stt_provider(settings)
        transcript = await stt.transcribe(audio_bytes, mime, resolved_lang)

        llm = create_llm_provider(settings)
        system_prompt = build_system_prompt(user_name=user_name)
        llm_reply = await llm.generate(
            system_prompt=system_prompt,
            messages=[LLMMessage(role="user", content=transcript.text)],
        )

        tts = create_tts_provider(settings)
        audio_out = await tts.synthesize(llm_reply.text, resolved_lang)
    except VoiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    except LLMProviderError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)
        ) from exc

    return TalkResponse(
        transcript=transcript.text,
        reply=llm_reply.text,
        language=audio_out.language,
        stt_provider=transcript.provider,
        llm_provider=llm_reply.provider,
        llm_model=llm_reply.model,
        tts_provider=audio_out.provider,
        tts_voice=audio_out.voice,
        audio_media_type=audio_out.media_type,
        audio_base64=base64.b64encode(audio_out.audio_bytes).decode("ascii"),
    )
