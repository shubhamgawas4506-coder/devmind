from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from backend.database.session import (
    get_db,
    get_session_factory,
)
from backend.main import create_app
from backend.models import User, UserSession
from backend.security.rate_limit import auth_limiter
from backend.security.tokens import hash_token


@pytest.fixture
def account():
    return {
        "email": f"test-{uuid4().hex}@example.com",
        "display_name": "DevMind Test",
        "password": "Secure-test-password-2026",
    }


@pytest.fixture
def auth_client(account):
    factory = get_session_factory(testing=True)

    def override_db():
        with factory() as db:
            yield db

    app = create_app()
    app.dependency_overrides[get_db] = override_db

    with auth_limiter.lock:
        auth_limiter.events.clear()

    try:
        with TestClient(app) as client:
            yield client
    finally:
        with factory() as db:
            db.execute(delete(User).where(User.email == account["email"]))
            db.commit()

        app.dependency_overrides.clear()


def register(client, account):
    return client.post(
        "/api/v1/auth/register",
        json=account,
    )


def test_registration(auth_client, account):
    response = register(auth_client, account)

    assert response.status_code == 201
    assert response.json()["user"]["email"] == account["email"]
    assert "password_hash" not in response.text
    assert auth_client.cookies.get("devmind_session")


def test_duplicate_registration(auth_client, account):
    assert register(auth_client, account).status_code == 201
    assert register(auth_client, account).status_code == 409


def test_short_password(auth_client, account):
    account["password"] = "short"

    assert register(auth_client, account).status_code == 422


def test_authenticated_user(auth_client, account):
    assert register(auth_client, account).status_code == 201

    response = auth_client.get("/api/v1/auth/me")

    assert response.status_code == 200
    assert response.json()["email"] == account["email"]


def test_unauthenticated_user(auth_client):
    response = auth_client.get("/api/v1/auth/me")

    assert response.status_code == 401


def test_login(auth_client, account):
    assert register(auth_client, account).status_code == 201

    auth_client.cookies.clear()

    response = auth_client.post(
        "/api/v1/auth/login",
        json={
            "email": account["email"],
            "password": account["password"],
        },
    )

    assert response.status_code == 200
    assert auth_client.cookies.get("devmind_session")


def test_wrong_password(auth_client, account):
    assert register(auth_client, account).status_code == 201

    auth_client.cookies.clear()

    response = auth_client.post(
        "/api/v1/auth/login",
        json={
            "email": account["email"],
            "password": "wrong-password",
        },
    )

    assert response.status_code == 401


def test_logout_requires_csrf(auth_client, account):
    assert register(auth_client, account).status_code == 201

    response = auth_client.post("/api/v1/auth/logout")

    assert response.status_code == 403


def test_logout_revokes_session(auth_client, account):
    result = register(auth_client, account)
    assert result.status_code == 201

    token = auth_client.cookies.get("devmind_session")
    csrf = result.json()["csrf_token"]

    response = auth_client.post(
        "/api/v1/auth/logout",
        headers={"X-CSRF-Token": csrf},
    )

    assert response.status_code == 200

    assert auth_client.get("/api/v1/auth/me").status_code == 401

    factory = get_session_factory(testing=True)

    with factory() as db:
        session = db.scalar(
            select(UserSession).where(UserSession.token_hash == hash_token(token))
        )

        assert session.revoked_at is not None


def test_password_and_token_not_stored_raw(auth_client, account):
    assert register(auth_client, account).status_code == 201

    token = auth_client.cookies.get("devmind_session")

    factory = get_session_factory(testing=True)

    with factory() as db:
        user = db.scalar(select(User).where(User.email == account["email"]))

        session = db.scalar(select(UserSession).where(UserSession.user_id == user.id))

        assert user.password_hash.startswith("$argon2id$")
        assert user.password_hash != account["password"]
        assert session.token_hash == hash_token(token)
        assert session.token_hash != token


def test_cross_origin_registration_rejected(auth_client, account):
    response = auth_client.post(
        "/api/v1/auth/register",
        json=account,
        headers={"Origin": "https://untrusted.example"},
    )

    assert response.status_code == 403


def test_session_cookie_security(auth_client, account):
    response = register(auth_client, account)

    cookies = response.headers.get_list("set-cookie")

    session_cookie = next(
        cookie for cookie in cookies if cookie.startswith("devmind_session=")
    ).lower()

    assert "httponly" in session_cookie
    assert "samesite=strict" in session_cookie
