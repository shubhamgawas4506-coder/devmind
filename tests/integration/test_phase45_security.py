from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from backend.database.session import get_db, get_session_factory
from backend.main import create_app
from backend.models.session import UserSession
from backend.models.user import User
from backend.security.rate_limit import auth_limiter
from backend.security.tokens import hash_token


@pytest.fixture
def security_account():
    factory = get_session_factory(testing=True)
    application = create_app()

    def override_database():
        with factory() as database:
            try:
                yield database
            except Exception:
                database.rollback()
                raise

    application.dependency_overrides[get_db] = override_database

    email = f"security-{uuid4().hex}@example.com"
    password = "SecurityTestPassword123!"

    with auth_limiter.lock:
        auth_limiter.events.clear()

    try:
        with TestClient(application) as client:
            response = client.post(
                "/api/v1/auth/register",
                json={
                    "email": email,
                    "display_name": "Security Test",
                    "password": password,
                },
            )

            assert response.status_code == 201

            yield client, factory, email, password

    finally:
        application.dependency_overrides.clear()

        with factory() as database:
            database.execute(delete(User).where(User.email == email))
            database.commit()

        with auth_limiter.lock:
            auth_limiter.events.clear()


def test_expired_session_is_rejected(security_account):
    client, factory, _, _ = security_account

    token = client.cookies.get("devmind_session")

    with factory() as database:
        session = database.scalar(
            select(UserSession).where(UserSession.token_hash == hash_token(token))
        )

        assert session is not None

        session.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)

        database.commit()

    response = client.get("/api/v1/auth/me")
    assert response.status_code == 401


def test_revoked_session_is_rejected(security_account):
    client, factory, _, _ = security_account

    token = client.cookies.get("devmind_session")

    with factory() as database:
        session = database.scalar(
            select(UserSession).where(UserSession.token_hash == hash_token(token))
        )

        assert session is not None

        session.revoked_at = datetime.now(timezone.utc)
        database.commit()

    response = client.get("/api/v1/auth/me")
    assert response.status_code == 401


def test_invalid_session_token_is_rejected(security_account):
    client, _, _, _ = security_account

    client.cookies.clear()

    client.cookies.set(
        "devmind_session",
        "invalid-session-token",
    )

    response = client.get("/api/v1/auth/me")
    assert response.status_code == 401


def test_missing_csrf_cannot_create_workspace(security_account):
    client, _, _, _ = security_account

    response = client.post(
        "/api/v1/workspaces",
        json={
            "name": "Unauthorized Workspace",
            "description": "",
        },
    )

    assert response.status_code == 403


def test_forged_csrf_cannot_create_workspace(security_account):
    client, _, _, _ = security_account

    response = client.post(
        "/api/v1/workspaces",
        headers={"X-CSRF-Token": "forged-token"},
        json={
            "name": "Unauthorized Workspace",
            "description": "",
        },
    )

    assert response.status_code == 403


def test_cross_origin_login_is_rejected(security_account):
    client, _, email, password = security_account

    response = client.post(
        "/api/v1/auth/login",
        headers={"Origin": "https://untrusted.example"},
        json={
            "email": email,
            "password": password,
        },
    )

    assert response.status_code == 403


def test_login_rate_limit(security_account):
    client, _, email, _ = security_account

    statuses = []

    for _ in range(6):
        response = client.post(
            "/api/v1/auth/login",
            json={
                "email": email,
                "password": "IncorrectPassword123!",
            },
        )

        statuses.append(response.status_code)

    assert statuses[:5] == [401] * 5
    assert statuses[-1] == 429


def test_test_database_is_isolated():
    factory = get_session_factory(testing=True)

    with factory() as database:
        bind = database.get_bind()

        assert bind.url.database == "devmind_v1_test"
        assert bind.url.username == "devmind_v1_test_app"


def test_application_database_is_separate():
    factory = get_session_factory(testing=False)

    with factory() as database:
        bind = database.get_bind()

        assert bind.url.database == "devmind_v1"
        assert bind.url.username == "devmind_v1_app"


def test_account_api_has_timeout(client):
    response = client.get("/js/core/account-api.js")

    assert response.status_code == 200
    assert "AbortSignal.timeout(" in response.text
