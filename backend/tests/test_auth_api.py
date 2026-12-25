from __future__ import annotations

from collections.abc import Generator
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from argon2 import PasswordHasher, Type
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.core.config import settings
from app.core.rate_limit import reset_auth_rate_limit
from app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    needs_rehash,
    verify_password,
)
from app.main import app
from app.models.user import User
from app.services import auth_service
from app.services.auth_service import InvalidCredentialsError, login_user

VALID_PASSWORD = "StrongPass123!"
REGISTER_PAYLOAD = {
    "email": "analyst@example.com",
    "full_name": "  Aryan Analyst  ",
    "password": VALID_PASSWORD,
}


@pytest.fixture()
def auth_client(db_engine: Engine) -> Generator[TestClient, None, None]:
    def override_get_db() -> Generator[Session, None, None]:
        with Session(db_engine) as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    reset_auth_rate_limit()
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.pop(get_db, None)
        reset_auth_rate_limit()


def _register(
    client: TestClient,
    *,
    email: str = REGISTER_PAYLOAD["email"],
    full_name: str = REGISTER_PAYLOAD["full_name"],
    password: str = VALID_PASSWORD,
):
    return client.post(
        "/api/auth/register",
        json={"email": email, "full_name": full_name, "password": password},
    )


def _login(
    client: TestClient,
    *,
    email: str = REGISTER_PAYLOAD["email"],
    password: str = VALID_PASSWORD,
):
    return client.post(
        "/api/auth/login",
        json={"email": email, "password": password},
    )


def test_successful_registration(
    auth_client: TestClient,
    db_engine: Engine,
) -> None:
    response = _register(auth_client)

    assert response.status_code == 201
    body = response.json()
    assert set(body) == {"id", "email", "full_name", "is_active", "created_at"}
    assert body["email"] == "analyst@example.com"
    assert body["full_name"] == "Aryan Analyst"
    assert body["is_active"] is True
    assert "password" not in body
    assert "password_hash" not in body
    assert VALID_PASSWORD not in response.text

    with Session(db_engine) as session:
        user = session.scalar(select(User).where(User.id == body["id"]))
        assert user is not None
        assert user.password_hash.startswith("$argon2id$")
        assert verify_password(VALID_PASSWORD, user.password_hash) is True
        assert user.password_hash not in response.text


def test_registration_normalizes_email_and_rejects_duplicates(
    auth_client: TestClient,
    db_engine: Engine,
) -> None:
    first = _register(
        auth_client,
        email="  Analyst.User@Example.COM ",
        full_name="First User",
    )
    assert first.status_code == 201
    assert first.json()["email"] == "analyst.user@example.com"

    duplicate = _register(
        auth_client,
        email="analyst.user@example.com",
        full_name="Second User",
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["detail"] == "Email is already registered"

    with Session(db_engine) as session:
        assert session.scalar(select(func.count()).select_from(User)) == 1


@pytest.mark.parametrize(
    "payload",
    [
        {
            "email": "not-an-email",
            "full_name": "Valid Name",
            "password": VALID_PASSWORD,
        },
        {
            "email": "user@localhost",
            "full_name": "Valid Name",
            "password": VALID_PASSWORD,
        },
        {
            "email": "valid@example.com",
            "full_name": "Valid Name",
            "password": "short",
        },
        {
            "email": "valid@example.com",
            "full_name": "Valid Name",
            "password": "a" * 129,
        },
        {
            "email": "valid@example.com",
            "full_name": "   ",
            "password": VALID_PASSWORD,
        },
        {
            "email": "valid@example.com",
            "full_name": "a" * 101,
            "password": VALID_PASSWORD,
        },
    ],
)
def test_invalid_registration_inputs_are_rejected(
    auth_client: TestClient,
    db_engine: Engine,
    payload: dict[str, str],
) -> None:
    response = auth_client.post("/api/auth/register", json=payload)

    assert response.status_code == 422
    with Session(db_engine) as session:
        assert session.scalar(select(func.count()).select_from(User)) == 0


def test_successful_login_returns_token_with_expected_expiration(
    auth_client: TestClient,
) -> None:
    registered = _register(auth_client)
    assert registered.status_code == 201
    user_id = registered.json()["id"]

    response = _login(
        auth_client,
        email="  ANALYST@Example.com ",
        password=VALID_PASSWORD,
    )

    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "bearer"
    assert isinstance(body["access_token"], str) and body["access_token"]
    expected_expires_in = settings.access_token_expire_minutes * 60
    assert body["expires_in"] == expected_expires_in
    assert body["user"]["id"] == user_id
    assert body["user"]["email"] == "analyst@example.com"
    assert body["user"]["full_name"] == "Aryan Analyst"
    assert "password" not in body["user"]
    assert "password_hash" not in body["user"]

    claims = decode_access_token(body["access_token"])
    assert claims["sub"] == str(user_id)
    assert claims["exp"] - claims["iat"] == expected_expires_in


def test_incorrect_password_and_unknown_email_return_same_generic_error(
    auth_client: TestClient,
) -> None:
    assert _register(auth_client).status_code == 201

    wrong_password = _login(auth_client, password="WrongPass123!")
    unknown_email = _login(auth_client, email="nobody@example.com")

    assert wrong_password.status_code == 401
    assert unknown_email.status_code == 401
    assert wrong_password.json() == {"detail": "Incorrect email or password"}
    assert unknown_email.json() == wrong_password.json()


def test_me_returns_authenticated_user_without_password_fields(
    auth_client: TestClient,
    db_engine: Engine,
) -> None:
    registered = _register(auth_client)
    assert registered.status_code == 201
    login_response = _login(auth_client)
    assert login_response.status_code == 200
    token = login_response.json()["access_token"]

    response = auth_client.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["id"] == registered.json()["id"]
    assert body["email"] == "analyst@example.com"
    assert "password" not in body
    assert "password_hash" not in body
    assert VALID_PASSWORD not in response.text

    with Session(db_engine) as session:
        stored_hash = session.scalar(
            select(User.password_hash).where(User.id == body["id"])
        )
        assert stored_hash is not None
        assert stored_hash not in response.text


def test_me_rejects_missing_malformed_and_expired_tokens(
    auth_client: TestClient,
) -> None:
    secret_setting = settings.jwt_secret_key
    assert secret_setting is not None
    secret = secret_setting.get_secret_value()
    assert secret
    now = datetime.now(timezone.utc)
    expired_token = jwt.encode(
        {
            "sub": "1",
            "iat": now - timedelta(hours=2),
            "exp": now - timedelta(hours=1),
        },
        secret,
        algorithm="HS256",
    )

    cases = [
        {},
        {"Authorization": "Bearer not-a-jwt"},
        {"Authorization": f"Bearer {expired_token}"},
    ]

    for headers in cases:
        response = auth_client.get("/api/auth/me", headers=headers)
        assert response.status_code == 401
        assert response.json() == {"detail": "Could not validate credentials"}
        assert response.headers["www-authenticate"] == "Bearer"


def test_inactive_user_is_rejected_on_me_and_login(
    auth_client: TestClient,
    db_engine: Engine,
) -> None:
    registered = _register(auth_client)
    assert registered.status_code == 201
    user_id = registered.json()["id"]

    with Session(db_engine) as session:
        user = session.get(User, user_id)
        assert user is not None
        user.is_active = False
        session.commit()

    token = create_access_token(user_id)
    me_response = auth_client.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert me_response.status_code == 401
    assert me_response.json() == {"detail": "Could not validate credentials"}
    assert me_response.headers["www-authenticate"] == "Bearer"

    login_response = _login(auth_client)
    assert login_response.status_code == 401
    assert login_response.json() == {"detail": "Incorrect email or password"}


def test_password_hash_never_appears_in_api_responses(
    auth_client: TestClient,
    db_engine: Engine,
) -> None:
    register_response = _register(auth_client)
    assert register_response.status_code == 201
    user_id = register_response.json()["id"]

    with Session(db_engine) as session:
        stored_hash = session.scalar(
            select(User.password_hash).where(User.id == user_id)
        )
        assert stored_hash is not None

    login_response = _login(auth_client)
    assert login_response.status_code == 200
    token = login_response.json()["access_token"]

    me_response = auth_client.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert me_response.status_code == 200

    for response in (register_response, login_response, me_response):
        assert "password_hash" not in response.text
        assert VALID_PASSWORD not in response.text
        assert stored_hash not in response.text


def test_login_endpoint_is_rate_limited(auth_client: TestClient) -> None:
    for _ in range(settings.auth_rate_limit_max_requests):
        response = _login(auth_client, email="nobody@example.com")
        assert response.status_code == 401

    limited = _login(auth_client, email="nobody@example.com")
    assert limited.status_code == 429
    assert int(limited.headers["Retry-After"]) > 0


def test_register_endpoint_is_rate_limited(auth_client: TestClient) -> None:
    for index in range(settings.auth_rate_limit_max_requests):
        response = _register(
            auth_client,
            email=f"user{index}@example.com",
            full_name=f"User {index}",
        )
        assert response.status_code == 201

    limited = _register(
        auth_client,
        email="blocked@example.com",
        full_name="Blocked User",
    )
    assert limited.status_code == 429
    assert int(limited.headers["Retry-After"]) > 0


def test_login_upgrades_outdated_password_hash(
    auth_client: TestClient,
    db_engine: Engine,
) -> None:
    outdated_hasher = PasswordHasher(
        time_cost=1,
        memory_cost=8192,
        parallelism=1,
        type=Type.ID,
    )
    old_hash = outdated_hasher.hash(VALID_PASSWORD)
    assert needs_rehash(old_hash) is True

    with Session(db_engine) as session:
        user = User(
            email="legacy@example.com",
            full_name="Legacy User",
            password_hash=old_hash,
        )
        session.add(user)
        session.commit()
        user_id = user.id

    response = _login(auth_client, email="legacy@example.com")
    assert response.status_code == 200

    with Session(db_engine) as session:
        updated = session.get(User, user_id)
        assert updated is not None
        assert updated.password_hash != old_hash
        assert needs_rehash(updated.password_hash) is False
        assert verify_password(VALID_PASSWORD, updated.password_hash) is True


def test_unknown_email_login_performs_dummy_password_verification(
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[str, str]] = []

    def recording_verify(plain_password: str, hashed_password: str) -> bool:
        calls.append((plain_password, hashed_password))
        return False

    monkeypatch.setattr(auth_service, "verify_password", recording_verify)

    with pytest.raises(InvalidCredentialsError):
        login_user(
            db_session,
            email="nobody@example.com",
            password="SomePassword123!",
        )

    assert len(calls) == 1
    assert calls[0][0] == "SomePassword123!"
    assert calls[0][1].startswith("$argon2id$")
    assert calls[0][1] == auth_service._DUMMY_PASSWORD_HASH


def test_hash_password_dummy_hash_is_valid_argon2id() -> None:
    assert auth_service._DUMMY_PASSWORD_HASH.startswith("$argon2id$")
    assert verify_password(
        "bharat-terminal-dummy-password-timing-check",
        auth_service._DUMMY_PASSWORD_HASH,
    )
    assert hash_password("different-password") != auth_service._DUMMY_PASSWORD_HASH
