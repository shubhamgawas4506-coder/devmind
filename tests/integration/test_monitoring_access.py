from backend.core.config import settings


def test_monitoring_requires_authentication(accounts):
    from fastapi.testclient import TestClient

    from backend.main import create_app

    with TestClient(create_app()) as client:
        response = client.get("/api/v1/monitoring")

    assert response.status_code == 401


def test_monitoring_disabled_by_default(accounts, monkeypatch):
    monkeypatch.setattr(settings, "monitoring_operator_id", "")

    owner, _, _, _ = accounts
    response = owner.get("/api/v1/monitoring")

    assert response.status_code == 403
