from backend.core.config import settings


def test_security_headers(client):
    response = client.get("/health")

    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["Referrer-Policy"] == "no-referrer"


def test_environment_file_not_public(client):
    response = client.get("/.env")
    assert response.status_code == 404


def test_api_keys_not_exposed(client):
    response = client.get("/api/v1/system/providers")

    assert response.status_code == 200

    secrets = [
        settings.secret_key.get_secret_value(),
        settings.gemini_api_key.get_secret_value(),
        settings.mistral_api_key.get_secret_value(),
    ]

    for secret in secrets:
        if secret:
            assert secret not in response.text


def test_api_responses_not_cached(client):
    response = client.get("/api/v1/system/providers")
    assert response.headers["Cache-Control"] == "no-store"


def test_storage_not_public(client):
    response = client.get("/storage/")
    assert response.status_code == 404
