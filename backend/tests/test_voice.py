import base64

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.voice.base import sanitize_text_for_tts

TEST_TOKEN = "test-super-secret-flora-token-2026"
AUTH_HEADERS = {"Authorization": f"Bearer {TEST_TOKEN}"}


def make_voice_client(
    stt_provider: str = "mock",
    tts_provider: str = "mock",
    max_audio_bytes: int = 1024,
    tts_max_chars: int = 100,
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
    )
    return TestClient(create_app(cfg))


def test_voice_config_requires_auth_and_hides_secrets() -> None:
    client = make_voice_client()
    assert client.get("/api/v1/voice/config").status_code == 401
    resp = client.get("/api/v1/voice/config", headers=AUTH_HEADERS)
    assert resp.status_code == 200
    assert TEST_TOKEN not in resp.text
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
        "/api/v1/voice/tts",
        headers=AUTH_HEADERS,
        json={"text": "Hello, I am Flora."},
    )
    assert en.status_code == 200
    assert en.headers["content-type"] == "audio/wav"
    assert en.headers["x-flora-language"] == "en"
    assert en.content.startswith(b"RIFF")

    bn = client.post(
        "/api/v1/voice/tts",
        headers=AUTH_HEADERS,
        json={"text": "হ্যালো, আমি ফ্লোরা।"},
    )
    assert bn.status_code == 200
    assert bn.headers["x-flora-language"] == "bn"
    assert bn.headers["x-flora-voice"] == "bn-BD-NabanitaNeural"


def test_tts_rejects_text_over_limit() -> None:
    client = make_voice_client(tts_max_chars=50)
    resp = client.post(
        "/api/v1/voice/tts",
        headers=AUTH_HEADERS,
        json={"text": "a" * 60},
    )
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
    assert body["transcript"]
    assert body["reply"]
    assert body["language"] == "bn"
    assert base64.b64decode(body["audio_base64"]).startswith(b"RIFF")
