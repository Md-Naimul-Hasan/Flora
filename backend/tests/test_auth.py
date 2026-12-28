from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app

MASTER_TOKEN = "test-master-flora-pairing-token-2026"
MASTER_HEADERS = {"Authorization": f"Bearer {MASTER_TOKEN}"}


def make_auth_client(
    allow_static_token_auth: bool = False,
    session_ttl_minutes: int = 360,
    session_max_active: int = 25,
    pair_rate_limit_per_minute: int = 20,
    rate_limit_per_minute: int = 60,
) -> TestClient:
    cfg = Settings(
        _env_file=None,
        APP_NAME="Flora",
        APP_ENV="development",
        FLORA_AUTH_TOKEN=MASTER_TOKEN,
        ALLOWED_ORIGINS="http://localhost:5173",
        RATE_LIMIT_PER_MINUTE=rate_limit_per_minute,
        SESSION_TTL_MINUTES=session_ttl_minutes,
        SESSION_MAX_ACTIVE=session_max_active,
        PAIR_RATE_LIMIT_PER_MINUTE=pair_rate_limit_per_minute,
        ALLOW_STATIC_TOKEN_AUTH=allow_static_token_auth,
        LLM_PROVIDER="mock",
        STT_PROVIDER="mock",
        TTS_PROVIDER="mock",
    )
    return TestClient(create_app(cfg))


def _pair(client: TestClient, label: str = "My Phone") -> dict:
    resp = client.post(
        "/api/v1/auth/pair",
        headers=MASTER_HEADERS,
        json={"device_label": label},
    )
    assert resp.status_code == 200
    return resp.json()


def test_pair_requires_master_token_and_hashes_stored_secret() -> None:
    client = make_auth_client(allow_static_token_auth=False)
    assert client.post("/api/v1/auth/pair").status_code == 401
    assert (
        client.post(
            "/api/v1/auth/pair",
            headers={"Authorization": "Bearer wrong-token-value-123456"},
        ).status_code
        == 401
    )

    paired = _pair(client, "  Phone\x00PWA  ")
    session_token = paired["access_token"]
    assert session_token != MASTER_TOKEN
    assert MASTER_TOKEN not in str(paired)
    assert paired["token_type"] == "bearer"
    assert paired["device_label"] == "PhonePWA"
    assert paired["expires_in"] == 360 * 60

    store = client.app.state.session_store
    assert session_token not in store._sessions
    assert store.active_count() == 1


def test_strict_mode_blocks_master_token_on_api_routes() -> None:
    client = make_auth_client(allow_static_token_auth=False)
    assert client.get("/api/v1/voice/config", headers=MASTER_HEADERS).status_code == 401

    paired = _pair(client)
    session_headers = {"Authorization": f"Bearer {paired['access_token']}"}
    cfg_resp = client.get("/api/v1/voice/config", headers=session_headers)
    assert cfg_resp.status_code == 200
    assert cfg_resp.headers["cache-control"] == "no-store"

    info = client.get("/api/v1/auth/session", headers=session_headers)
    assert info.status_code == 200
    assert info.json()["auth_type"] == "session"
    assert info.json()["session_id"] == paired["session_id"]


def test_refresh_rotates_and_revokes_previous_token() -> None:
    client = make_auth_client(allow_static_token_auth=False)
    first = _pair(client)
    old_headers = {"Authorization": f"Bearer {first['access_token']}"}

    refreshed = client.post("/api/v1/auth/refresh", headers=old_headers)
    assert refreshed.status_code == 200
    new_token = refreshed.json()["access_token"]
    assert new_token != first["access_token"]

    assert client.get("/api/v1/voice/config", headers=old_headers).status_code == 401
    new_headers = {"Authorization": f"Bearer {new_token}"}
    assert client.get("/api/v1/voice/config", headers=new_headers).status_code == 200


def test_logout_and_logout_all() -> None:
    client = make_auth_client(allow_static_token_auth=False)
    s1 = _pair(client, "Device 1")
    s2 = _pair(client, "Device 2")
    h1 = {"Authorization": f"Bearer {s1['access_token']}"}
    h2 = {"Authorization": f"Bearer {s2['access_token']}"}

    assert client.post("/api/v1/auth/logout-all", headers=h2).status_code == 401
    out = client.post("/api/v1/auth/logout", headers=h1)
    assert out.status_code == 200 and out.json()["revoked"] is True
    assert client.get("/api/v1/voice/config", headers=h1).status_code == 401
    assert client.get("/api/v1/voice/config", headers=h2).status_code == 200

    kill = client.post("/api/v1/auth/logout-all", headers=MASTER_HEADERS)
    assert kill.status_code == 200 and kill.json()["revoked_count"] == 1
    assert client.get("/api/v1/voice/config", headers=h2).status_code == 401


def test_session_expiry_and_eviction(monkeypatch) -> None:
    now = [1000.0]
    monkeypatch.setattr("app.core.sessions.time.monotonic", lambda: now[0])

    client = make_auth_client(
        allow_static_token_auth=False,
        session_ttl_minutes=1,
        session_max_active=2,
    )
    expiring = _pair(client, "Temp")
    exp_headers = {"Authorization": f"Bearer {expiring['access_token']}"}
    assert client.get("/api/v1/voice/config", headers=exp_headers).status_code == 200

    now[0] += 61.0
    assert client.get("/api/v1/voice/config", headers=exp_headers).status_code == 401

    p1 = _pair(client, "D1")
    p2 = _pair(client, "D2")
    p3 = _pair(client, "D3")
    assert (
        client.get(
            "/api/v1/voice/config",
            headers={"Authorization": f"Bearer {p1['access_token']}"},
        ).status_code
        == 401
    )
    assert (
        client.get(
            "/api/v1/voice/config",
            headers={"Authorization": f"Bearer {p2['access_token']}"},
        ).status_code
        == 200
    )
    assert (
        client.get(
            "/api/v1/voice/config",
            headers={"Authorization": f"Bearer {p3['access_token']}"},
        ).status_code
        == 200
    )


def test_pair_rate_limit_blocks_brute_force() -> None:
    client = make_auth_client(pair_rate_limit_per_minute=2)
    bad = {"Authorization": "Bearer wrong-attempt-secret-0000"}
    assert client.post("/api/v1/auth/pair", headers=bad).status_code == 401
    assert client.post("/api/v1/auth/pair", headers=bad).status_code == 401
    blocked = client.post("/api/v1/auth/pair", headers=bad)
    assert blocked.status_code == 429
    assert "retry-after" in blocked.headers


def test_legacy_static_mode_still_allows_master_token() -> None:
    client = make_auth_client(allow_static_token_auth=True)
    resp = client.get("/api/v1/auth/session", headers=MASTER_HEADERS)
    assert resp.status_code == 200
    assert resp.json()["auth_type"] == "master"
