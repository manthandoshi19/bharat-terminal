import base64
import hashlib
import json
import logging
import os
from pathlib import Path
import secrets
import subprocess
import sys

from fastapi.exceptions import RequestValidationError
from fastapi.testclient import TestClient
from pydantic import ValidationError
import pytest

from app.core.config import Settings
from app.core.rate_limit import reset_auth_rate_limit
from app.main import create_app

ORIGIN = "https://terminal.example.org"
SECOND = "https://admin.example.org:8443"
SYNTHETIC = base64.urlsafe_b64encode(hashlib.sha512(b"m10-settings-test").digest()).decode()


def config(environment="production", origins=ORIGIN):
    return Settings(
        _env_file=None, environment=environment, allowed_origins=origins,
        jwt_secret_key=SYNTHETIC, database_url="sqlite:///:memory:",
    )


@pytest.mark.parametrize("env", ["development", "dev", "test", "testing",
                                 "production", "staging", "custom"])
def test_public_routes(env):
    expected = 200 if env in ("development", "dev", "test", "testing") else 404
    with TestClient(create_app(config(env))) as client:
        for path in ("/docs", "/redoc", "/openapi.json"):
            assert client.get(path).status_code == expected
        assert client.get("/api/health").json()["status"] == "ok"
        assert client.get("/api/auth/me").status_code == 401


@pytest.mark.parametrize("origin", [
    None, "", " ", "*", "null", "invalid", "https://*.example.org",
    "https://", "https:///host", "http://localhost:5173", "ftp://example.org",
    "https://user:pass@host", "https://user@host", ORIGIN + "/", ORIGIN + "/path",
    ORIGIN + "?", ORIGIN + "?a=b", ORIGIN + "#", ORIGIN + "#part",
    ORIGIN + ":", ORIGIN + ":0", ORIGIN + ":65536", ORIGIN + ":abc",
    ORIGIN + ",", "," + ORIGIN, ORIGIN + ", ," + SECOND,
    "https://bad..host", "https://-bad.host", "https://host%00.example",
    "https://[::1]bad", "https://[::1", "https://127.1",
    "https://host" + chr(92) + "other", "https://ho" + chr(10) + "st",
])
def test_reject_invalid_origins(origin):
    with pytest.raises(ValidationError, match="ALLOWED_ORIGINS"):
        config(origins=origin)


def test_strict_startup_requires_origins(tmp_path):
    cwd = tmp_path / "isolated" / "run"
    cwd.mkdir(parents=True)
    env = dict(os.environ, ENVIRONMENT="production", JWT_SECRET_KEY=SYNTHETIC,
               DATABASE_URL="sqlite:///:memory:", PYTHONPATH=str(Path(__file__).resolve().parents[1]))
    env.pop("ALLOWED_ORIGINS", None)
    for overrides in ({}, {"ALLOWED_ORIGINS": "*"}):
        result = subprocess.run(
            [sys.executable, "-B", "-c", "import app.main"], cwd=cwd,
            env=env | overrides, capture_output=True, text=True, timeout=60,
        )
        assert result.returncode != 0
        assert "ALLOWED_ORIGINS" in result.stderr
        assert SYNTHETIC not in result.stderr


def test_normalization():
    assert config(origins=f" {ORIGIN.upper()}:443, {SECOND}, {ORIGIN} ").allowed_origins_list == [
        ORIGIN, SECOND
    ]
    assert config("dev", "http://[::1]:5173,http://127.0.0.1:5173").allowed_origins_list == [
        "http://[::1]:5173", "http://127.0.0.1:5173"
    ]


@pytest.mark.parametrize("origin,allowed", [
    (ORIGIN, True), (SECOND, True), (ORIGIN + ".evil.example", False),
    (ORIGIN + ":8443", False), ("null", False), (ORIGIN + "/", False),
])
def test_cors(origin, allowed):
    with TestClient(create_app(config(origins=f"{ORIGIN},{SECOND}"))) as client:
        check_cors(client, origin, allowed)


def test_development_default(monkeypatch):
    monkeypatch.delenv("ALLOWED_ORIGINS", raising=False)
    dev = Settings(_env_file=None, environment="development")
    with TestClient(create_app(dev)) as client:
        check_cors(client, "http://localhost:5173", True)


def check_cors(client, origin, allowed):
    headers = {"Origin": origin}
    preflight = client.options("/api/health", headers={
        **headers, "Access-Control-Request-Method": "GET",
        "Access-Control-Request-Headers": "Authorization, Content-Type",
    })
    assert preflight.status_code == (200 if allowed else 400)
    actual = client.get("/api/health", headers=headers)
    assert actual.status_code == 200
    for response in (actual, preflight):
        assert response.headers.get("access-control-allow-origin") == (origin if allowed else None)
        assert "access-control-allow-credentials" not in response.headers


@pytest.fixture
def client(caplog):
    caplog.set_level(logging.INFO)
    reset_auth_rate_limit()
    try:
        with TestClient(create_app(config())) as http:
            yield http
    finally:
        reset_auth_rate_limit()


def check_safe(response, marker, caplog):
    assert response.status_code == 422
    data = response.json()
    assert marker not in response.text
    assert marker not in json.dumps(data)
    assert marker not in caplog.text
    assert data["detail"]
    assert all(set(item) == {"loc", "msg"} for item in data["detail"])
    return data["detail"]


def test_registration_password(client, caplog):
    marker = secrets.token_hex(3)
    response = client.post("/api/auth/register", json={
        "email": "test@example.org", "full_name": "Example", "password": marker,
    })
    detail = check_safe(response, marker, caplog)
    assert detail[0]["loc"] == ["body", "password"]
    assert "8 characters" in detail[0]["msg"]


def test_login_multiple_errors(client, caplog):
    marker = secrets.token_hex(16)
    response = client.post("/api/auth/login", json={
        "email": marker, "password": marker * 5,
    }, headers={"Authorization": "Bearer " + marker})
    detail = check_safe(response, marker, caplog)
    assert {item["loc"][-1] for item in detail} == {"email", "password"}
    assert any("valid email" in item["msg"] for item in detail)


def test_nested_credentials(client, caplog):
    marker = secrets.token_hex(16)
    response = client.post("/api/auth/register", json={
        "password": {"password_confirmation": marker, "api_key": marker,
                     "access_token": marker, "refresh_token": marker},
        marker: marker,
    })
    check_safe(response, marker, caplog)


def test_malformed_json(client, caplog):
    marker = secrets.token_hex(16)
    response = client.post("/api/auth/login", content='{"password":"' + marker,
                           headers={"Content-Type": "application/json"})
    assert check_safe(response, marker, caplog)[0]["msg"] == "Malformed JSON body."


def test_untrusted_validation_metadata(caplog):
    marker = secrets.token_hex(16)
    app = create_app(config())

    @app.post("/probe")
    def probe():
        raise RequestValidationError([{
            "loc": ("body", "nested", 0, marker, "email"),
            "msg": marker, "type": marker, "input": marker,
            "ctx": {"error": ValueError(marker), "object": object()},
        }], body=marker)

    with TestClient(app) as http:
        detail = check_safe(http.post("/probe"), marker, caplog)
        assert detail[0]["loc"] == ["body", "email"]
