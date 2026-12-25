from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

import jwt
import pytest
from argon2 import PasswordHasher, Type
from fastapi import Depends, FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import (
    DEV_JWT_SECRET_KEY,
    MAX_JWT_SECRET_LENGTH,
    MIN_JWT_SECRET_LENGTH,
    Settings,
    settings,
)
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
    assert secret is not None
    value = secret.get_secret_value()
    assert value
    return value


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
# Configuration / environment and JWT secret behavior
# ---------------------------------------------------------------------------


_STRONG_SYNTHETIC_SECRET = "Zx9Qw2Er7Ty4Ui1Op6As3Df8Gh5Jk0Lm"
_PERIOD_20_PATTERN = "Zx9Qw2Er7Ty4Ui1Op6As"
_LONG_PERIOD_PATTERN = (
    _STRONG_SYNTHETIC_SECRET + "Nv6Bc5Xv4Za3Sd2Fg1Hj0Kl9Pq8Wr7TyQ"
)
_LARGE_PERIOD_PATTERN = "".join(
    base64.urlsafe_b64encode(
        hashlib.sha256(f"m10-large-period-{index}".encode("ascii")).digest()
    )
    .decode("ascii")
    .rstrip("=")
    for index in range(12)
)[:512]
_KNOWN_INSECURE_SECRETS = [
    DEV_JWT_SECRET_KEY,
    "replace-with-a-strong-random-secret-key",
    "dev-only-insecure-change-me-generate-a-real-secret",
    "secret",
    "password",
    "changeme",
    "your-secret-key",
    "jwt-secret",
]


def _clear_jwt_env(monkeypatch: pytest.MonkeyPatch) -> None:
    # Keep strict-environment JWT cases independent of deployment configuration.
    monkeypatch.setenv("ALLOWED_ORIGINS", "https://terminal.example.org")
    for env_name in ("JWT_SECRET_KEY", "JWT_ALGORITHM", "ENVIRONMENT"):
        monkeypatch.delenv(env_name, raising=False)


def test_missing_environment_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_jwt_env(monkeypatch)

    with pytest.raises(ValidationError, match="ENVIRONMENT"):
        Settings(_env_file=None)


@pytest.mark.parametrize("environment", ["", "   ", "\t\n"])
def test_blank_environment_fails(
    monkeypatch: pytest.MonkeyPatch,
    environment: str,
) -> None:
    _clear_jwt_env(monkeypatch)

    with pytest.raises(ValidationError, match="ENVIRONMENT"):
        Settings(_env_file=None, environment=environment)


@pytest.mark.parametrize(
    "environment",
    ["development", "dev", "test", "testing", " DEVELOPMENT "],
)
def test_development_environments_use_development_fallback(
    monkeypatch: pytest.MonkeyPatch,
    environment: str,
) -> None:
    _clear_jwt_env(monkeypatch)

    development = Settings(_env_file=None, environment=environment)
    assert development.environment == environment.strip().lower()
    assert development.jwt_secret_key is not None
    assert development.jwt_secret_key.get_secret_value() == DEV_JWT_SECRET_KEY
    assert development.jwt_algorithm == "HS256"
    assert development.access_token_expire_minutes == 60
    assert development.auth_rate_limit_max_requests > 0
    assert development.auth_rate_limit_window_seconds > 0


def test_development_environment_uses_explicit_strong_secret(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_jwt_env(monkeypatch)

    development = Settings(
        _env_file=None,
        environment="development",
        jwt_secret_key=_STRONG_SYNTHETIC_SECRET,
    )
    assert development.jwt_secret_key is not None
    assert development.jwt_secret_key.get_secret_value() == _STRONG_SYNTHETIC_SECRET


@pytest.mark.parametrize("secret", [None, "", "   ", "\t\n"])
def test_production_rejects_missing_or_blank_secret(
    monkeypatch: pytest.MonkeyPatch,
    secret: str | None,
) -> None:
    _clear_jwt_env(monkeypatch)

    with pytest.raises(ValidationError, match="JWT_SECRET_KEY"):
        Settings(_env_file=None, environment="production", jwt_secret_key=secret)


@pytest.mark.parametrize("secret", _KNOWN_INSECURE_SECRETS)
def test_production_rejects_known_insecure_secret_values(
    monkeypatch: pytest.MonkeyPatch,
    secret: str,
) -> None:
    _clear_jwt_env(monkeypatch)

    for variant in (secret, secret.upper(), f"  {secret}  ", f"\t{secret.title()}\n"):
        with pytest.raises(ValidationError, match="JWT_SECRET_KEY"):
            Settings(
                _env_file=None,
                environment="production",
                jwt_secret_key=variant,
            )


@pytest.mark.parametrize(
    "secret",
    [
        "password" * 4,
        "secret" * 6,
        "SECRET" * 6,
        "a" * 32,
        "A" * 32,
        "0" * 32,
        "12345678901234567890123456789012",
        "abc" * 11,
        "ab12" * 8,
        "letmein" * 5,
        "qwerty" * 6,
        "password" + "x" * 24,
        "Password" + "x" * 24,
        "secret" + "!" * 26,
        "SECRET" + "0" * 26,
        "password" * 2 + "1234567890" * 2,
        "password" * 3 + "Ab12CdEf",
        "secret" * 5 + "ab",
        "  " + "a" * 32 + "  ",
        "password" + "123456" + "x" * 18,
        "password" + "abc123" + "x" * 18,
        "secret" + "abc123" + "x" * 20,
        "password" + "qwerty" + "x" * 18,
        "passwordqwertyuiopasdfghjklzxcvbnm",
        "password1qaz2wsx3edc4rfv5tgb6yhn",
    ],
)
def test_production_rejects_repeated_or_low_complexity_secrets(
    monkeypatch: pytest.MonkeyPatch,
    secret: str,
) -> None:
    _clear_jwt_env(monkeypatch)
    assert len(secret.strip()) >= MIN_JWT_SECRET_LENGTH

    with pytest.raises(ValidationError, match="repeated or low-complexity"):
        Settings(
            _env_file=None,
            environment="production",
            jwt_secret_key=secret,
        )


@pytest.mark.parametrize(
    "secret",
    [
        "admin" + "123456" + "x" * 21,
        "adminadmin" + "123456" + "x" * 16,
        "welcome" + "123456" + "x" * 19,
        "letmein" + "123456" + "x" * 19,
        "qwerty" + "123456" + "x" * 20,
        "root" + "123456" + "x" * 22,
        "guest" + "123456" + "x" * 21,
        "p@ssw0rd" + "123456" + "x" * 18,
        "Passw0rd" + "123456" + "x" * 18,
        "administrator" + "1234" + "x" * 17,
        "qwertyuiopasdfghjklzxcvbnm" + "x" * 6,
        "zxcvbnm" + "123456" + "x" * 19,
    ],
)
def test_production_rejects_unlisted_weak_bases_with_predictable_padding(
    monkeypatch: pytest.MonkeyPatch,
    secret: str,
) -> None:
    _clear_jwt_env(monkeypatch)
    assert len(secret) >= MIN_JWT_SECRET_LENGTH

    with pytest.raises(ValidationError, match="repeated or low-complexity"):
        Settings(
            _env_file=None,
            environment="production",
            jwt_secret_key=secret,
        )


@pytest.mark.parametrize(
    "secret",
    [
        "password" + "q1w2e3r4t5y6u7" + "x" * 10,
        "secret" + "q1w2e3r4t5y6u7" + "x" * 12,
        "q1w2e3r4t5y6u7" + "x" * 18,
        "1qaz2wsx3edc4rfv5tgb6yhn" + "x" * 8,
    ],
)
def test_production_rejects_alternating_keyboard_walks(
    monkeypatch: pytest.MonkeyPatch,
    secret: str,
) -> None:
    _clear_jwt_env(monkeypatch)
    assert len(secret) >= MIN_JWT_SECRET_LENGTH

    with pytest.raises(ValidationError, match="repeated or low-complexity"):
        Settings(
            _env_file=None,
            environment="production",
            jwt_secret_key=secret,
        )


@pytest.mark.parametrize(
    "secret",
    [
        "123456" + "x" * 26,
        "abcdef" + "x" * 26,
        "x" * 32,
        "ab" * 16,
        ("abc" * 11)[:-1],
    ],
)
def test_production_rejects_numeric_alphabetic_repeated_and_short_period_padding(
    monkeypatch: pytest.MonkeyPatch,
    secret: str,
) -> None:
    _clear_jwt_env(monkeypatch)
    assert len(secret) >= MIN_JWT_SECRET_LENGTH

    with pytest.raises(ValidationError, match="repeated or low-complexity"):
        Settings(
            _env_file=None,
            environment="production",
            jwt_secret_key=secret,
        )


@pytest.mark.parametrize(
    "secret",
    [
        "!" + ("qwertyuiopasdfghj" * 2)[1:],
        ("qwertyuiopasdfghj" * 2)[:-1] + "!",
        "!" + ("qwertyuiopasdfghj" * 2)[:-1][1:],
        ("qwertyuiopasdfghj" * 2)[:-1][:-1] + "!",
    ],
)
def test_production_rejects_supplied_near_periodic_edge_deviations(
    monkeypatch: pytest.MonkeyPatch,
    secret: str,
) -> None:
    _clear_jwt_env(monkeypatch)

    with pytest.raises(ValidationError, match="repeated or low-complexity"):
        Settings(
            _env_file=None,
            environment="production",
            jwt_secret_key=secret,
        )


@pytest.mark.parametrize(
    "secret",
    [
        ("qwertyuiopasdfghj" * 2)[:-1],
        ("Zx9Qw2Er7Ty4Ui1Op6As" * 2)[:-1],
        ("Zx9Qw2Er7Ty4Ui1Op6As" * 2),
        (_STRONG_SYNTHETIC_SECRET * 2)[:-1],
        _STRONG_SYNTHETIC_SECRET * 2,
    ],
)
def test_production_rejects_truncated_and_exact_repeating_patterns(
    monkeypatch: pytest.MonkeyPatch,
    secret: str,
) -> None:
    _clear_jwt_env(monkeypatch)

    with pytest.raises(ValidationError, match="repeated or low-complexity"):
        Settings(
            _env_file=None,
            environment="production",
            jwt_secret_key=secret,
        )


def test_periodicity_handles_patterns_longer_than_64_characters(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_jwt_env(monkeypatch)
    assert len(_LONG_PERIOD_PATTERN) == 65

    single = Settings(
        _env_file=None,
        environment="production",
        jwt_secret_key=_LONG_PERIOD_PATTERN,
    )
    assert single.jwt_secret_key is not None
    assert single.jwt_secret_key.get_secret_value() == _LONG_PERIOD_PATTERN

    for secret in (
        _LONG_PERIOD_PATTERN * 2,
        (_LONG_PERIOD_PATTERN * 2)[:-1],
    ):
        with pytest.raises(ValidationError, match="repeated or low-complexity"):
            Settings(
                _env_file=None,
                environment="production",
                jwt_secret_key=secret,
            )


@pytest.mark.parametrize(
    ("pattern", "expected_period"),
    [
        (_PERIOD_20_PATTERN, 20),
        (_STRONG_SYNTHETIC_SECRET, 32),
        (_LONG_PERIOD_PATTERN, 65),
        (_LARGE_PERIOD_PATTERN, 512),
    ],
    ids=["period-20", "period-32", "period-65", "period-512"],
)
def test_production_rejects_exact_and_truncated_periods(
    monkeypatch: pytest.MonkeyPatch,
    pattern: str,
    expected_period: int,
) -> None:
    _clear_jwt_env(monkeypatch)
    assert len(pattern) == expected_period

    for secret in (pattern * 2, (pattern * 2)[:-1]):
        with pytest.raises(ValidationError, match="repeated or low-complexity"):
            Settings(
                _env_file=None,
                environment="production",
                jwt_secret_key=secret,
            )


def test_single_long_non_repeating_patterns_are_accepted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_jwt_env(monkeypatch)

    for pattern in (
        _STRONG_SYNTHETIC_SECRET,
        _LONG_PERIOD_PATTERN,
        _LARGE_PERIOD_PATTERN,
    ):
        loaded = Settings(
            _env_file=None,
            environment="production",
            jwt_secret_key=pattern,
        )
        assert loaded.jwt_secret_key is not None
        assert loaded.jwt_secret_key.get_secret_value() == pattern


@pytest.mark.parametrize(
    "pattern",
    [
        _STRONG_SYNTHETIC_SECRET,
        _LONG_PERIOD_PATTERN,
        _LARGE_PERIOD_PATTERN,
    ],
    ids=["period-32", "period-65", "period-512"],
)
@pytest.mark.parametrize(
    "variant",
    [
        "exact-first",
        "exact-last",
        "truncated-first",
        "truncated-last",
    ],
)
def test_production_rejects_one_character_edge_deviations(
    monkeypatch: pytest.MonkeyPatch,
    pattern: str,
    variant: str,
) -> None:
    _clear_jwt_env(monkeypatch)
    repeated = pattern * 2
    truncated = repeated[:-1]
    if variant == "exact-first":
        secret = "!" + repeated[1:]
    elif variant == "exact-last":
        secret = repeated[:-1] + "!"
    elif variant == "truncated-first":
        secret = "!" + truncated[1:]
    else:
        secret = truncated[:-1] + "!"

    with pytest.raises(ValidationError, match="repeated or low-complexity"):
        Settings(
            _env_file=None,
            environment="production",
            jwt_secret_key=secret,
        )


@pytest.mark.parametrize(
    "secret",
    [
        "please-change-me-now-0123456789abcdef",
        "this-is-a-placeholder-secret-0123456789",
        "my-dev-only-secret-0123456789abcdef",
        "example-secret-0123456789abcdefghij",
        "your-secret-key-0123456789abcdefghij",
    ],
)
def test_production_rejects_placeholder_patterns(
    monkeypatch: pytest.MonkeyPatch,
    secret: str,
) -> None:
    _clear_jwt_env(monkeypatch)

    with pytest.raises(ValidationError, match="JWT_SECRET_KEY"):
        Settings(
            _env_file=None,
            environment="production",
            jwt_secret_key=secret,
        )


@pytest.mark.parametrize(
    "secret",
    [
        "x",
        "A1b2C3d4",
        "Q7m2Lp9Xr4Tz8Vn6Kc3Jf5Hd1Ws0AbC",
    ],
)
def test_production_rejects_short_secrets(
    monkeypatch: pytest.MonkeyPatch,
    secret: str,
) -> None:
    _clear_jwt_env(monkeypatch)
    assert len(secret) < MIN_JWT_SECRET_LENGTH

    with pytest.raises(ValidationError, match="at least 32"):
        Settings(
            _env_file=None,
            environment="production",
            jwt_secret_key=secret,
        )


def test_production_accepts_synthetic_strong_secret(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_jwt_env(monkeypatch)

    production = Settings(
        _env_file=None,
        environment=" production ",
        jwt_secret_key=f"  {_STRONG_SYNTHETIC_SECRET}  ",
    )
    assert production.environment == "production"
    assert production.jwt_secret_key is not None
    assert production.jwt_secret_key.get_secret_value() == _STRONG_SYNTHETIC_SECRET


@pytest.mark.parametrize("weak_word", ["password", "secret", "admin", "welcome"])
def test_production_accepts_strong_secret_containing_weak_word_substring(
    monkeypatch: pytest.MonkeyPatch,
    weak_word: str,
) -> None:
    _clear_jwt_env(monkeypatch)
    secret = f"Zx9Qw2Er{weak_word}7Ty4Ui1Op6As3Df8Gh5Jk0Lm"

    loaded = Settings(
        _env_file=None,
        environment="production",
        jwt_secret_key=secret,
    )
    assert loaded.jwt_secret_key is not None
    assert loaded.jwt_secret_key.get_secret_value() == secret


def test_production_accepts_strong_secret_containing_embedded_short_placeholder(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_jwt_env(monkeypatch)
    secret = "Zx9Qw2Ertodo7Ty4Ui1Op6As3Df8Gh5Jk0Lm"

    loaded = Settings(
        _env_file=None,
        environment="production",
        jwt_secret_key=secret,
    )
    assert loaded.jwt_secret_key is not None
    assert loaded.jwt_secret_key.get_secret_value() == secret


def test_production_accepts_generated_token_urlsafe_secrets(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_jwt_env(monkeypatch)

    for _ in range(500):
        secret = secrets.token_urlsafe(32)
        loaded = Settings(
            _env_file=None,
            environment="production",
            jwt_secret_key=secret,
        )
        assert loaded.jwt_secret_key is not None
        assert loaded.jwt_secret_key.get_secret_value() == secret


def test_excessively_long_secret_is_rejected_without_leaking(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_jwt_env(monkeypatch)
    canary = "SyntheticLeakCanary_" + "x" * MAX_JWT_SECRET_LENGTH
    assert len(canary) > MAX_JWT_SECRET_LENGTH

    with pytest.raises(ValidationError, match=f"at most {MAX_JWT_SECRET_LENGTH}") as exc_info:
        Settings(
            _env_file=None,
            environment="production",
            jwt_secret_key=canary,
        )
    exc = exc_info.value
    for rendered in (str(exc), repr(exc), repr(exc.errors()), exc.json()):
        assert canary not in rendered


@pytest.mark.parametrize(
    "environment",
    ["production", "staging", "preview", "prod", "custom-env"],
)
def test_custom_non_development_environments_cannot_use_development_fallback(
    monkeypatch: pytest.MonkeyPatch,
    environment: str,
) -> None:
    _clear_jwt_env(monkeypatch)

    for secret in (None, "", "   ", DEV_JWT_SECRET_KEY):
        with pytest.raises(ValidationError):
            Settings(
                _env_file=None,
                environment=environment,
                jwt_secret_key=secret,
            )

    configured = Settings(
        _env_file=None,
        environment=environment,
        jwt_secret_key=_STRONG_SYNTHETIC_SECRET,
    )
    assert configured.environment == environment
    assert configured.jwt_secret_key is not None
    assert configured.jwt_secret_key.get_secret_value() == _STRONG_SYNTHETIC_SECRET


def test_secret_values_do_not_leak_in_repr_or_validation_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_jwt_env(monkeypatch)

    short_canary = "SyntheticLeakCanary_short"
    with pytest.raises(ValidationError) as exc_info:
        Settings(
            _env_file=None,
            environment="production",
            jwt_secret_key=short_canary,
        )
    exc = exc_info.value
    assert "JWT_SECRET_KEY" in str(exc)
    for rendered in (str(exc), repr(exc), repr(exc.errors()), exc.json()):
        assert short_canary not in rendered

    strong_canary = _STRONG_SYNTHETIC_SECRET
    with pytest.raises(ValidationError) as exc_info:
        Settings(
            _env_file=None,
            environment="production",
            jwt_secret_key=strong_canary,
            jwt_algorithm="RS256",
        )
    exc = exc_info.value
    assert "JWT_ALGORITHM" in str(exc)
    for rendered in (str(exc), repr(exc), repr(exc.errors()), exc.json()):
        assert strong_canary not in rendered

    low_complexity_canary = "SyntheticCanary_" * 3
    with pytest.raises(ValidationError, match="repeated or low-complexity") as exc_info:
        Settings(
            _env_file=None,
            environment="production",
            jwt_secret_key=low_complexity_canary,
        )
    exc = exc_info.value
    for rendered in (str(exc), repr(exc), repr(exc.errors()), exc.json()):
        assert low_complexity_canary not in rendered

    loaded = Settings(
        _env_file=None,
        environment="production",
        jwt_secret_key=strong_canary,
    )
    assert strong_canary not in repr(loaded)
    assert strong_canary not in str(loaded)
    assert strong_canary not in repr(loaded.jwt_secret_key)
    assert strong_canary not in repr(loaded.model_dump())


def test_algorithm_restriction_remains_hs256(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_jwt_env(monkeypatch)

    with pytest.raises(ValidationError, match="JWT_ALGORITHM"):
        Settings(
            _env_file=None,
            environment="development",
            jwt_algorithm="RS256",
        )
    with pytest.raises(ValidationError, match="JWT_ALGORITHM"):
        Settings(
            _env_file=None,
            environment="production",
            jwt_secret_key=_STRONG_SYNTHETIC_SECRET,
            jwt_algorithm="RS512",
        )


def test_env_example_has_no_runtime_development_fallback() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    content = (repo_root / ".env.example").read_text(encoding="utf-8")

    assert DEV_JWT_SECRET_KEY not in content
    jwt_lines = [
        line.strip()
        for line in content.splitlines()
        if line.strip().startswith("JWT_SECRET_KEY=")
    ]
    assert len(jwt_lines) == 1
    assert jwt_lines[0].split("=", 1)[1].strip() == ""
    assert "ENVIRONMENT=development" in content
    assert "secrets.token_urlsafe(32)" in content


def test_startup_import_fails_for_invalid_production_configuration(
    tmp_path: Path,
) -> None:
    backend_root = Path(__file__).resolve().parents[1]
    isolated_cwd = tmp_path / "isolated" / "run"
    isolated_cwd.mkdir(parents=True)

    base_env = os.environ.copy()
    for env_name in ("ENVIRONMENT", "JWT_SECRET_KEY", "JWT_ALGORITHM"):
        base_env.pop(env_name, None)
    existing_pythonpath = base_env.get("PYTHONPATH")
    base_env["PYTHONPATH"] = (
        str(backend_root)
        if not existing_pythonpath
        else str(backend_root) + os.pathsep + existing_pythonpath
    )
    base_env["PYTHONDONTWRITEBYTECODE"] = "1"

    synthetic_canary = "SyntheticStartupCanary_short"
    repeated_canary = "SyntheticStartupRepeatedCanary_" * 2
    scenarios = [
        ({}, "ENVIRONMENT", None),
        (
            {"ENVIRONMENT": "production", "JWT_SECRET_KEY": ""},
            "JWT_SECRET_KEY",
            None,
        ),
        (
            {"ENVIRONMENT": "production", "JWT_SECRET_KEY": synthetic_canary},
            "JWT_SECRET_KEY",
            synthetic_canary,
        ),
        (
            {"ENVIRONMENT": "production", "JWT_SECRET_KEY": repeated_canary},
            "JWT_SECRET_KEY",
            repeated_canary,
        ),
        (
            {"ENVIRONMENT": "production", "JWT_SECRET_KEY": DEV_JWT_SECRET_KEY},
            "JWT_SECRET_KEY",
            DEV_JWT_SECRET_KEY,
        ),
    ]

    for overrides, expected_variable, supplied_secret in scenarios:
        run_env = base_env.copy()
        run_env.update(overrides)
        result = subprocess.run(
            [sys.executable, "-B", "-c", "import app.main"],
            cwd=isolated_cwd,
            env=run_env,
            capture_output=True,
            text=True,
            timeout=60,
        )
        output = (result.stdout or "") + (result.stderr or "")
        assert result.returncode != 0
        assert expected_variable in output
        if supplied_secret is not None:
            assert supplied_secret not in output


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
