from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from backend.ai.providers.contracts import ProviderError
from backend.api.v1 import ai
from backend.database.session import get_db
from backend.security.dependencies import (
    require_auth,
    require_csrf,
)
from backend.security.rate_limit import RateLimiter


@pytest.fixture
def application(monkeypatch):
    app = FastAPI()
    app.include_router(ai.router)

    db = Mock()

    auth = (
        SimpleNamespace(id="test-user"),
        SimpleNamespace(),
    )

    app.dependency_overrides[get_db] = lambda: db

    app.dependency_overrides[require_auth] = lambda: auth
    app.dependency_overrides[require_csrf] = lambda: auth

    for name in ("user_limiter", "ip_limiter", "global_limiter"):
        monkeypatch.setattr(ai, name, RateLimiter())

    return app


@pytest.fixture
def client(application):
    with TestClient(application) as client:
        yield client


def test_provider_dashboard(client):
    response = client.get("/ai/providers")

    assert response.status_code == 200
    assert len(response.json()["providers"]) == 6
    assert response.json()["cloud_consent_required"] is True


def test_generation_requires_auth(application):
    def deny():
        raise HTTPException(status_code=401)

    application.dependency_overrides[require_csrf] = deny

    with TestClient(application) as client:
        response = client.post(
            "/ai/generate",
            json={"prompt": "test"},
        )

    assert response.status_code == 401


def test_generation_requires_csrf(application):
    def deny():
        raise HTTPException(status_code=403)

    application.dependency_overrides[require_csrf] = deny

    with TestClient(application) as client:
        response = client.post(
            "/ai/generate",
            json={"prompt": "test"},
        )

    assert response.status_code == 403


def test_no_cloud_consent(client):
    response = client.post(
        "/ai/generate",
        json={"prompt": "test"},
    )

    assert response.status_code == 403
    assert response.json()["error"]["code"] == ("no_eligible_provider")


def test_strict_consent(client):
    response = client.post(
        "/ai/generate",
        json={
            "prompt": "test",
            "allow_cloud": "true",
        },
    )

    assert response.status_code == 422


def test_invalid_provider(client):
    response = client.post(
        "/ai/generate",
        json={
            "prompt": "test",
            "preferred": "unknown",
        },
    )

    assert response.status_code == 422


def test_extra_fields_rejected(client):
    response = client.post(
        "/ai/generate",
        json={
            "prompt": "test",
            "base_url": "http://example.com",
        },
    )

    assert response.status_code == 422


def test_body_limit(client):
    response = client.post(
        "/ai/generate",
        json={"prompt": "x" * 140000},
    )

    assert response.status_code == 413


def test_content_type(client):
    response = client.post(
        "/ai/generate",
        content="test",
        headers={"Content-Type": "text/plain"},
    )

    assert response.status_code == 415


def test_invalid_json(client):
    response = client.post(
        "/ai/generate",
        content="{",
        headers={"Content-Type": "application/json"},
    )

    assert response.status_code == 422


def test_generation_success(client, monkeypatch):
    def generate(payload):
        assert payload.allow_cloud is True
        assert payload.preferred == "groq"

        return {
            "result": {
                "provider": "groq",
                "text": "READY",
            },
            "attempts": [],
            "fallback_used": False,
        }

    monkeypatch.setattr(ai.ai_service, "generate", generate)

    response = client.post(
        "/ai/generate",
        json={
            "prompt": "test",
            "preferred": "groq",
            "allow_cloud": True,
        },
    )

    assert response.status_code == 200
    assert response.json()["result"]["text"] == "READY"


def test_embedding_success(client, monkeypatch):
    def embed(payload):
        assert payload.allow_cloud is False

        return {
            "dimensions": 384,
            "vectors": [[0.0] * 384],
        }

    monkeypatch.setattr(ai.ai_service, "embeddings", embed)

    response = client.post(
        "/ai/embeddings",
        json={"texts": ["test"]},
    )

    assert response.status_code == 200
    assert response.json()["dimensions"] == 384


def test_provider_error(client, monkeypatch):
    def generate(payload):
        raise ProviderError("groq", "billing_required")

    monkeypatch.setattr(ai.ai_service, "generate", generate)

    response = client.post(
        "/ai/generate",
        json={
            "prompt": "test",
            "allow_cloud": True,
        },
    )

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "billing_required"


def test_rate_limit(client, monkeypatch):
    monkeypatch.setattr(
        ai.ai_service,
        "generate",
        lambda payload: {"ok": True},
    )

    for _ in range(4):
        response = client.post(
            "/ai/generate",
            json={"prompt": "test"},
        )

        assert response.status_code == 200

    response = client.post(
        "/ai/generate",
        json={"prompt": "test"},
    )

    assert response.status_code == 429
    assert response.headers["Retry-After"] == "60"
