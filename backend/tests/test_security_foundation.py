from __future__ import annotations

import base64
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from argon2 import PasswordHasher, Type
from fastapi import Depends, FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import DEV_JWT_SECRET_KEY, Settings, settings
from app.core.rate_limit import (
    SlidingWindowRateLimiter,
    auth_rate_limit,
    reset_auth_rate_limit,
)
from app.core.security import (
    InvalidAccessTokenError,
    create_access_token,
    decode_access_token,
    hash_password,
    needs_rehash,
    verify_password,
)


# ---------------------------------------------------------------------------
# Password security
# ---------------------------------------------------------------------------


def test_password_hashing_and_verification() -> None:
    password = "Correct-Horse-Battery-Staple-9!"
    hashed = hash_password(password)

    assert hashed.startswith("$argon2id$")
    assert password not in hashed
    assert verify_password(password, hashed) is True
    # Unique salt per hash.
    assert hash_password(password) != hashed


def test_incorrect_password_rejection() -> None:
    hashed = hash_password("right-password-123")

    assert verify_password("wrong-password-123", hashed) is False
    assert verify_password("", hashed) is False
    assert verify_password("right-password-123", "not-a-valid-hash") is False
    assert verify_password("right-password-123", "") is False


def test_argon2_rehash_detection() -> None:
    current_hash = hash_password("rehash-check-password")
    assert needs_rehash(current_hash) is False

    outdated_hasher = PasswordHasher(
        time_cost=1,
        memory_cost=8192,
        parallelism=1,
        type=Type.ID,
    )
    outdated_hash = outdated_hasher.hash("rehash-check-password")
    assert needs_rehash(outdated_hash) is True

    assert needs_rehash("not-a-valid-hash") is True
    assert needs_rehash("") is True


# ---------------------------------------------------------------------------
# JWT security
# ---------------------------------------------------------------------------


def _jwt_secret() -> str:
    secret = settings.jwt_secret_key
    assert secret
    return secret


def _encode_claims(claims: dict[str, object]) -> str:
    return jwt.encode(claims, _jwt_secret(), algorithm="HS256")


def test_valid_access_token_decoding() -> None:
    token = create_access_token(42)

    assert jwt.get_unverified_header(token)["alg"] == "HS256"

    claims = decode_access_token(token)
    assert claims["sub"] == "42"
    assert isinstance(claims["iat"], int)
    assert isinstance(claims["exp"], int)
    assert claims["exp"] - claims["iat"] == settings.access_token_expire_minutes * 60


def test_create_access_token_rejects_invalid_user_ids() -> None:
    for invalid_user_id in (0, -1, True, "42", 1.5):
        with pytest.raises(ValueError):
            create_access_token(invalid_user_id)  # type: ignore[arg-type]


def test_expired_access_token_is_rejected() -> None:
    now = datetime.now(timezone.utc)
    expired_token = _encode_claims(
        {
            "sub": "42",
            "iat": now - timedelta(hours=2),
            "exp": now - timedelta(hours=1),
        }
    )

    with pytest.raises(InvalidAccessTokenError):
        decode_access_token(expired_token)


def test_invalid_access_tokens_are_rejected() -> None:
    now = datetime.now(timezone.utc)
    valid_claims = {
        "sub": "42",
        "iat": now,
        "exp": now + timedelta(minutes=5),
    }
    valid_token = create_access_token(42)

    malformed_tokens = [
        "",
        "   ",
        "not-a-jwt",
        valid_token[:-1] + ("a" if valid_token[-1] != "a" else "b"),
        jwt.encode(
            valid_claims,
            "wrong-secret-key-that-is-at-least-32-bytes-long",
            algorithm="HS256",
        ),
        jwt.encode(
            valid_claims,
            _jwt_secret().ljust(64, "x"),
            algorithm="HS512",
        ),
        _encode_claims({"sub": "42", "iat": now}),
        _encode_claims({"sub": "42", "exp": now + timedelta(minutes=5)}),
        _encode_claims({"iat": now, "exp": now + timedelta(minutes=5)}),
        _encode_claims({"sub": "abc", "iat": now, "exp": now + timedelta(minutes=5)}),
        _encode_claims({"sub": "0", "iat": now, "exp": now + timedelta(minutes=5)}),
        _encode_claims({"sub": "-1", "iat": now, "exp": now + timedelta(minutes=5)}),
        _encode_claims({"sub": "01", "iat": now, "exp": now + timedelta(minutes=5)}),
        _encode_claims({"sub": 42, "iat": now, "exp": now + timedelta(minutes=5)}),
    ]

    # Hand-built alg=none token must also be rejected.
    def _b64url(data: dict[str, str]) -> str:
        raw = json.dumps(data, separators=(",", ":")).encode("utf-8")
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")

    none_token = (
        f"{_b64url({'alg': 'none', 'typ': 'JWT'})}."
        f"{_b64url({'sub': '42', 'iat': '0', 'exp': '0'})}."
    )
    malformed_tokens.append(none_token)

    for token in malformed_tokens:
        with pytest.raises(InvalidAccessTokenError):
            decode_access_token(token)


# ---------------------------------------------------------------------------
# Configuration / missing production secret behavior
# ---------------------------------------------------------------------------


def test_missing_or_placeholder_secret_fails_outside_development(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for env_name in ("JWT_SECRET_KEY", "JWT_ALGORITHM", "ENVIRONMENT"):
        monkeypatch.delenv(env_name, raising=False)

    with pytest.raises(ValidationError):
        Settings(_env_file=None, environment="production", jwt_secret_key=None)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, environment="production", jwt_secret_key="")
    with pytest.raises(ValidationError):
        Settings(_env_file=None, environment="staging", jwt_secret_key="   ")
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            environment="production",
            jwt_secret_key=DEV_JWT_SECRET_KEY,
        )
    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            environment="production",
            jwt_secret_key="replace-with-a-strong-random-secret-key",
        )

    production = Settings(
        _env_file=None,
        environment="production",
        jwt_secret_key="production-only-test-secret-0123456789abcdef",
    )
    assert production.jwt_secret_key == "production-only-test-secret-0123456789abcdef"


def test_development_defaults_and_algorithm_restriction(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    monkeypatch.delenv("JWT_ALGORITHM", raising=False)
    monkeypatch.delenv("ENVIRONMENT", raising=False)

    development = Settings(_env_file=None, environment="development")
    assert development.jwt_secret_key == DEV_JWT_SECRET_KEY
    assert development.jwt_algorithm == "HS256"
    assert development.access_token_expire_minutes == 60
    assert development.auth_rate_limit_max_requests > 0
    assert development.auth_rate_limit_window_seconds > 0

    with pytest.raises(ValidationError):
        Settings(
            _env_file=None,
            environment="development",
            jwt_algorithm="RS256",
        )


# ---------------------------------------------------------------------------
# Authentication rate limiting
# ---------------------------------------------------------------------------


class _FakeClock:
    def __init__(self, start: float = 1000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def test_rate_limit_threshold_retry_after_and_reset_behavior() -> None:
    clock = _FakeClock()
    limiter = SlidingWindowRateLimiter(
        max_requests=3,
        window_seconds=60,
        clock=clock,
    )

    for _ in range(3):
        assert limiter.check("192.0.2.10") == (True, 0)

    assert limiter.check("192.0.2.10") == (False, 60)
    # Other clients are unaffected.
    assert limiter.check("192.0.2.11") == (True, 0)

    clock.advance(59)
    assert limiter.check("192.0.2.10") == (False, 1)

    clock.advance(1)
    assert limiter.check("192.0.2.10") == (True, 0)

    # Explicit reset restores the full window immediately.
    limiter.reset("192.0.2.10")
    for _ in range(3):
        assert limiter.check("192.0.2.10") == (True, 0)
    assert limiter.check("192.0.2.10")[0] is False


def test_rate_limit_enforce_raises_http_429_with_retry_after() -> None:
    clock = _FakeClock()
    limiter = SlidingWindowRateLimiter(
        max_requests=2,
        window_seconds=30,
        clock=clock,
    )

    limiter.enforce("192.0.2.20")
    limiter.enforce("192.0.2.20")

    with pytest.raises(HTTPException) as exc_info:
        limiter.enforce("192.0.2.20")

    exc = exc_info.value
    assert exc.status_code == 429
    assert exc.headers == {"Retry-After": "30"}


def test_auth_rate_limit_dependency_returns_429_response() -> None:
    reset_auth_rate_limit()
    test_app = FastAPI()

    @test_app.get("/limited", dependencies=[Depends(auth_rate_limit)])
    def limited_endpoint() -> dict[str, bool]:
        return {"ok": True}

    try:
        with TestClient(test_app) as client:
            for _ in range(settings.auth_rate_limit_max_requests):
                response = client.get("/limited")
                assert response.status_code == 200

            limited = client.get("/limited")
            assert limited.status_code == 429
            assert int(limited.headers["Retry-After"]) > 0
    finally:
        reset_auth_rate_limit()


def test_rate_limiter_is_thread_safe() -> None:
    clock = _FakeClock()
    limiter = SlidingWindowRateLimiter(
        max_requests=5,
        window_seconds=60,
        clock=clock,
    )
    workers = 16
    barrier = threading.Barrier(workers)

    def attempt(_: int) -> bool:
        barrier.wait(timeout=5)
        allowed, _ = limiter.check("192.0.2.30")
        return allowed

    with ThreadPoolExecutor(max_workers=workers) as executor:
        results = list(executor.map(attempt, range(workers)))

    assert results.count(True) == 5
    assert results.count(False) == workers - 5
