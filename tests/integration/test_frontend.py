import pytest


def test_workspace_page(client):
    response = client.get("/workspace")

    assert response.status_code == 200
    assert 'id="page-content"' in response.text
    assert 'id="command-dialog"' in response.text


def test_landing_authentication_links(client):
    response = client.get("/")

    assert response.status_code == 200
    assert 'href="/auth?mode=login"' in response.text
    assert 'href="/auth?mode=register"' in response.text
    assert "data-entry-action" in response.text


@pytest.mark.parametrize(
    "path",
    [
        "/css/design.css",
        "/css/landing.css",
        "/css/workspace.css",
        "/js/landing.js",
        "/js/workspace.js",
        "/js/core/api.js",
        "/js/core/icons.js",
        "/js/core/preferences.js",
        "/js/modules/pages.js",
        "/assets/icons/favicon.svg",
    ],
)
def test_frontend_assets(client, path):
    response = client.get(path)

    assert response.status_code == 200
    assert response.content


def test_workspace_security_headers(client):
    response = client.get("/workspace")

    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["X-Content-Type-Options"] == "nosniff"


def test_workspace_does_not_expose_environment(client):
    response = client.get("/workspace")

    assert "GEMINI_API_KEY=" not in response.text
    assert "MISTRAL_API_KEY=" not in response.text
    assert "SECRET_KEY=" not in response.text
