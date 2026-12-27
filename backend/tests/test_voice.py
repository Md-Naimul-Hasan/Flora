import asyncio
import base64
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.voice.base import VoiceError, sanitize_text_for_tts
from app.voice.tts_providers import (
    MAX_TTS_AUDIO_BYTES,
    ElevenLabsTTSProvider,
    OpenAICompatibleTTSProvider,
)

TEST_TOKEN = "test-super-secret-flora-token-2026"
AUTH_HEADERS = {"Authorization": f"Bearer {TEST_TOKEN}"}


def make_voice_client(
    stt_provider: str = "mock",
    tts_provider: str = "mock",
    max_audio_bytes: int = 1024,
    tts_max_chars: int = 100,
    tts_api_key: str = "",
    tts_model: str = "",
    tts_base_url: str = "",
) -> TestClient:
    cfg = Settings(
        _env_file=None,
        APP_NAME="Flora",
        APP_ENV="development",
        FLORA_AUTH_TOKEN=TEST_TOKEN,
        ALLOWED_ORIGINS="http://localhost:5173",
        RATE_LIMIT_PER_MINUTE=30,
        LLM_PROVIDER="mock",
        STT_PROVIDER=stt_provider,
        TTS_PROVIDER=tts_provider,
        STT_MAX_AUDIO_BYTES=max_audio_bytes,
        TTS_MAX_CHARS=tts_max_chars,
        TTS_API_KEY=tts_api_key,
        TTS_MODEL=tts_model,
        TTS_BASE_URL=tts_base_url,
    )
    return TestClient(create_app(cfg))


def test_voice_config_requires_auth_and_hides_secrets() -> None:
    client = make_voice_client(tts_api_key="provider-secret-never-expose")
    assert client.get("/api/v1/voice/config").status_code == 401
    resp = client.get("/api/v1/voice/config", headers=AUTH_HEADERS)
    assert resp.status_code == 200
    assert TEST_TOKEN not in resp.text
    assert "provider-secret-never-expose" not in resp.text
    assert resp.headers["cache-control"] == "no-store"
    assert resp.json()["tts_provider"] == "mock"


def test_sanitize_text_for_tts_cleans_markdown() -> None:
    raw = "Hello **Naimul**! Check [docs](https://example.com) `ok` ```print(1)```"
    cleaned = sanitize_text_for_tts(raw)
    assert "**" not in cleaned
    assert "https://" not in cleaned
    assert "print(1)" not in cleaned
    assert "docs" in cleaned


def test_tts_mock_english_and_bangla_auto_voice() -> None:
    client = make_voice_client()
    en = client.post(
        "/api/v1/voice/tts", headers=AUTH_HEADERS, json={"text": "Hello, I am Flora."}
    )
    assert en.status_code == 200
    assert en.headers["content-type"] == "audio/wav"
    assert en.headers["x-flora-language"] == "en"
    assert en.content.startswith(b"RIFF")

    bn = client.post(
        "/api/v1/voice/tts", headers=AUTH_HEADERS, json={"text": "হ্যালো, আমি ফ্লোরা।"}
    )
    assert bn.status_code == 200
    assert bn.headers["x-flora-language"] == "bn"
    assert bn.headers["x-flora-voice"] == "bn-BD-NabanitaNeural"


def test_tts_rejects_text_over_limit() -> None:
    client = make_voice_client(tts_max_chars=50)
    resp = client.post("/api/v1/voice/tts", headers=AUTH_HEADERS, json={"text": "a" * 60})
    assert resp.status_code == 400


def test_stt_accepts_mobile_webm_with_codecs() -> None:
    client = make_voice_client(stt_provider="mock")
    resp = client.post(
        "/api/v1/voice/stt",
        headers=AUTH_HEADERS,
        files={"audio": ("voice.webm", b"dummy-audio", "audio/webm;codecs=opus")},
        data={"language": "bn"},
    )
    assert resp.status_code == 200
    assert resp.json()["language"] == "bn"
    assert resp.json()["text"]


def test_stt_rejects_bad_mime_and_oversized_audio() -> None:
    client = make_voice_client(max_audio_bytes=1024)
    bad_mime = client.post(
        "/api/v1/voice/stt",
        headers=AUTH_HEADERS,
        files={"audio": ("note.txt", b"not-audio", "text/plain")},
    )
    assert bad_mime.status_code == 415
    too_big = client.post(
        "/api/v1/voice/stt",
        headers=AUTH_HEADERS,
        files={"audio": ("big.wav", b"0" * 2048, "audio/wav")},
    )
    assert too_big.status_code == 413


def test_stt_browser_mode_returns_clear_error() -> None:
    client = make_voice_client(stt_provider="browser")
    resp = client.post(
        "/api/v1/voice/stt",
        headers=AUTH_HEADERS,
        files={"audio": ("clip.wav", b"audio", "audio/wav")},
    )
    assert resp.status_code == 400
    assert "browser" in resp.json()["detail"].lower()


def test_talk_end_to_end_mock_loop() -> None:
    client = make_voice_client(stt_provider="mock", tts_provider="mock")
    resp = client.post(
        "/api/v1/voice/talk",
        headers=AUTH_HEADERS,
        files={"audio": ("clip.wav", b"audio", "audio/wav")},
        data={"language": "bn", "user_name": "Naimul"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["transcript"] and body["reply"] and body["language"] == "bn"
    assert base64.b64decode(body["audio_base64"]).startswith(b"RIFF")


def test_tts_cloud_providers_require_api_key() -> None:
    el_client = make_voice_client(tts_provider="elevenlabs", tts_model="custom-model")
    assert el_client.post("/api/v1/voice/tts", headers=AUTH_HEADERS, json={"text": "Hi"}).status_code == 400

    oa_client = make_voice_client(
        tts_provider="openai_compatible",
        tts_model="custom-tts",
        tts_base_url="https://tts.example.com/v1",
    )
    assert oa_client.post("/api/v1/voice/tts", headers=AUTH_HEADERS, json={"text": "Hi"}).status_code == 400


def test_tts_elevenlabs_request_and_key_safety() -> None:
    async def ok_handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "https://api.elevenlabs.io/v1/text-to-speech/voiceEn123"
        assert request.headers["xi-api-key"] == "el-secret-key"
        body = json.loads(request.content)
        assert body == {"text": "Hello Flora", "model_id": "custom-model"}
        return httpx.Response(200, content=b"ID3fake", headers={"content-type": "audio/mpeg"})

    provider = ElevenLabsTTSProvider(
        api_key="el-secret-key",
        model="custom-model",
        voice_en="voiceEn123",
        voice_bn="",
        timeout_seconds=10,
        transport=httpx.MockTransport(ok_handler),
    )
    res = asyncio.run(provider.synthesize("Hello **Flora**"))
    assert res.audio_bytes == b"ID3fake" and res.media_type == "audio/mpeg"

    async def err_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, text="Unauthorized: el-secret-key")

    bad_provider = ElevenLabsTTSProvider(
        api_key="el-secret-key",
        model="custom-model",
        voice_en="voiceEn123",
        voice_bn="",
        timeout_seconds=10,
        transport=httpx.MockTransport(err_handler),
    )
    with pytest.raises(VoiceError) as exc_info:
        asyncio.run(bad_provider.synthesize("Hi"))
    assert "el-secret-key" not in str(exc_info.value)


def test_tts_openai_compatible_request_and_bangla_fallback() -> None:
    async def ok_handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "https://tts.example.com/v1/audio/speech"
        assert request.headers["authorization"] == "Bearer oa-secret-key"
        body = json.loads(request.content)
        assert body["model"] == "custom-tts"
        assert body["voice"] == "voiceName"
        assert body["input"] == "হ্যালো ফ্লোরা"
        assert body["response_format"] == "mp3"
        assert body["speed"] == 0.95
        return httpx.Response(200, content=b"ID3bn", headers={"content-type": "audio/mpeg"})

    provider = OpenAICompatibleTTSProvider(
        api_key="oa-secret-key",
        model="custom-tts",
        base_url="https://tts.example.com/v1/",
        voice_en="voiceName",
        voice_bn="",
        timeout_seconds=10,
        speed=0.95,
        transport=httpx.MockTransport(ok_handler),
    )
    res = asyncio.run(provider.synthesize("হ্যালো ফ্লোরা"))
    assert res.language == "bn" and res.voice == "voiceName" and res.audio_bytes == b"ID3bn"


def test_tts_cloud_provider_rejects_oversized_and_non_audio() -> None:
    async def big_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            content=b"0" * (MAX_TTS_AUDIO_BYTES + 1024),
            headers={"content-type": "audio/mpeg"},
        )

    big = OpenAICompatibleTTSProvider(
        api_key="k",
        model="m",
        base_url="https://tts.example.com/v1",
        voice_en="voiceName",
        voice_bn="",
        timeout_seconds=10,
        transport=httpx.MockTransport(big_handler),
    )
    with pytest.raises(VoiceError, match="size limit"):
        asyncio.run(big.synthesize("Hi"))

    async def html_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"<html>oops</html>", headers={"content-type": "text/html"})

    bad_ct = ElevenLabsTTSProvider(
        api_key="k",
        model="m",
        voice_en="voiceEn123",
        voice_bn="",
        timeout_seconds=10,
        transport=httpx.MockTransport(html_handler),
    )
    with pytest.raises(VoiceError, match="non-audio"):
        asyncio.run(bad_ct.synthesize("Hi"))
