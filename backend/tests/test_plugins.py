import json
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.plugins.registry import build_default_registry

MASTER_TOKEN = "test-master-plugin-token-2026-secure"
MASTER_HEADERS = {"Authorization": f"Bearer {MASTER_TOKEN}"}


def _make_client(
    tmp_path: Path,
    weather_transport: httpx.AsyncBaseTransport | None = None,
) -> tuple[TestClient, dict[str, str]]:
    cfg = Settings(
        _env_file=None,
        APP_NAME="Flora",
        APP_ENV="development",
        FLORA_AUTH_TOKEN=MASTER_TOKEN,
        ALLOWED_ORIGINS="http://localhost:5173",
        RATE_LIMIT_PER_MINUTE=60,
        ALLOW_STATIC_TOKEN_AUTH=False,
        LLM_PROVIDER="mock",
        STT_PROVIDER="mock",
        TTS_PROVIDER="mock",
    )
    app = create_app(cfg)
    app.state.plugin_registry = build_default_registry(
        notes_path=tmp_path / "notes.json",
        weather_transport=weather_transport,
    )
    client = TestClient(app)
    pair = client.post("/api/v1/auth/pair", headers=MASTER_HEADERS, json={})
    assert pair.status_code == 200
    session_headers = {"Authorization": f"Bearer {pair.json()['access_token']}"}
    return client, session_headers


def test_plugins_require_session_auth_and_only_expose_allowlist(tmp_path: Path) -> None:
    client, headers = _make_client(tmp_path)
    assert client.get("/api/v1/plugins").status_code == 401
    assert client.get("/api/v1/plugins", headers=MASTER_HEADERS).status_code == 401

    resp = client.get("/api/v1/plugins", headers=headers)
    assert resp.status_code == 200
    names = {item["name"] for item in resp.json()["plugins"]}
    assert names == {"calculator", "notes", "time", "weather"}

    assert (
        client.post(
            "/api/v1/plugins/shell/execute", headers=headers, json={"arguments": {}}
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/v1/plugins/BAD-NAME!/execute", headers=headers, json={"arguments": {}}
        ).status_code
        == 404
    )


def test_plugin_rejects_extra_fields(tmp_path: Path) -> None:
    client, headers = _make_client(tmp_path)
    bad_body = client.post(
        "/api/v1/plugins/time/execute",
        headers=headers,
        json={"arguments": {}, "extra": 123},
    )
    assert bad_body.status_code == 422

    bad_arg = client.post(
        "/api/v1/plugins/time/execute",
        headers=headers,
        json={"arguments": {"timezone": "UTC", "cmd": "whoami"}},
    )
    assert bad_arg.status_code == 422


def test_time_plugin_valid_and_invalid_zone(tmp_path: Path) -> None:
    client, headers = _make_client(tmp_path)
    ok = client.post(
        "/api/v1/plugins/time/execute",
        headers=headers,
        json={"arguments": {"timezone": "Asia/Dhaka"}},
    )
    assert ok.status_code == 200
    assert ok.json()["data"]["timezone"] == "Asia/Dhaka"
    assert ok.json()["data"]["utc_offset"] == "+06:00"

    bad = client.post(
        "/api/v1/plugins/time/execute",
        headers=headers,
        json={"arguments": {"timezone": "Mars/Olympus"}},
    )
    assert bad.status_code == 400


def test_calculator_safe_arithmetic_and_blocks_code_execution(tmp_path: Path) -> None:
    client, headers = _make_client(tmp_path)
    cases = [
        ("(2 + 3) * 4", 20),
        ("2 ** 10", 1024),
        ("0.1 + 0.2", 0.3),
        ("-5 + 2", -3),
        ("10 // 3", 3),
    ]
    for expr, expected in cases:
        resp = client.post(
            "/api/v1/plugins/calculator/execute",
            headers=headers,
            json={"arguments": {"expression": expr}},
        )
        assert resp.status_code == 200, expr
        assert resp.json()["data"]["result"] == expected

    blocked = [
        "__import__('os').system('whoami')",
        "open('secret.txt')",
        "9 ** 9 ** 9",
        "1e-10 ** -100",
        "(-2) ** 0.5",
        "True + 1",
        "1 / 0",
        "5 ^ 2",
        "(" * 20 + "1" + ")" * 20,
    ]
    for expr in blocked:
        resp = client.post(
            "/api/v1/plugins/calculator/execute",
            headers=headers,
            json={"arguments": {"expression": expr}},
        )
        assert resp.status_code == 400, f"Expected 400 for {expr}"


def test_weather_plugin_with_mock_transport(tmp_path: Path) -> None:
    async def handler(request: httpx.Request) -> httpx.Response:
        if "geocoding-api.open-meteo.com" in str(request.url):
            name = request.url.params.get("name", "")
            if name == "NowhereCity":
                return httpx.Response(200, json={"results": []})
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "name": "Dhaka",
                            "country": "Bangladesh",
                            "latitude": 23.71,
                            "longitude": 90.41,
                        }
                    ]
                },
            )
        return httpx.Response(
            200,
            json={
                "current_units": {"wind_speed_10m": "km/h"},
                "current": {
                    "temperature_2m": 26.5,
                    "relative_humidity_2m": 62,
                    "wind_speed_10m": 8.4,
                    "weather_code": 1,
                },
            },
        )

    client, headers = _make_client(tmp_path, httpx.MockTransport(handler))
    ok = client.post(
        "/api/v1/plugins/weather/execute",
        headers=headers,
        json={"arguments": {"city": "Dhaka"}},
    )
    assert ok.status_code == 200
    body = ok.json()["data"]
    assert body["location"] == "Dhaka, Bangladesh"
    assert body["temperature"] == 26.5
    assert body["condition"] == "Mainly clear"

    missing = client.post(
        "/api/v1/plugins/weather/execute",
        headers=headers,
        json={"arguments": {"city": "NowhereCity"}},
    )
    assert missing.status_code == 404


def test_notes_crud_unicode_and_delete_confirmation(tmp_path: Path) -> None:
    client, headers = _make_client(tmp_path)
    bn_text = "\u09b9\u09cd\u09af\u09be\u09b2\u09cb \u09ab\u09cd\u09b2\u09cb\u09b0\u09be"

    added = client.post(
        "/api/v1/plugins/notes/execute",
        headers=headers,
        json={"arguments": {"action": "add", "title": "Reminder", "content": bn_text}},
    )
    assert added.status_code == 200
    note_id = added.json()["data"]["note"]["id"]

    listed = client.post(
        "/api/v1/plugins/notes/execute",
        headers=headers,
        json={"arguments": {"action": "list"}},
    )
    assert listed.status_code == 200 and listed.json()["data"]["count"] == 1

    searched = client.post(
        "/api/v1/plugins/notes/execute",
        headers=headers,
        json={"arguments": {"action": "search", "query": "remind"}},
    )
    assert searched.status_code == 200 and searched.json()["data"]["count"] == 1

    needs_confirm = client.post(
        "/api/v1/plugins/notes/execute",
        headers=headers,
        json={"arguments": {"action": "delete", "note_id": note_id}},
    )
    assert needs_confirm.status_code == 200
    assert needs_confirm.json()["ok"] is False
    assert needs_confirm.json()["requires_confirmation"] is True

    still_there = client.post(
        "/api/v1/plugins/notes/execute",
        headers=headers,
        json={"arguments": {"action": "get", "note_id": note_id}},
    )
    assert still_there.status_code == 200
    assert still_there.json()["data"]["note"]["content"] == bn_text

    deleted = client.post(
        "/api/v1/plugins/notes/execute",
        headers=headers,
        json={"arguments": {"action": "delete", "note_id": note_id, "confirm": True}},
    )
    assert deleted.status_code == 200 and deleted.json()["ok"] is True

    gone = client.post(
        "/api/v1/plugins/notes/execute",
        headers=headers,
        json={"arguments": {"action": "get", "note_id": note_id}},
    )
    assert gone.status_code == 404

    stored = json.loads((tmp_path / "notes.json").read_text(encoding="utf-8"))
    assert stored == []
