import pytest


def test_auth_page(client):
    response = client.get("/auth")
    assert response.status_code == 200
    assert 'id="dm-auth-form"' in response.text
    assert 'id="dm-password"' in response.text
    assert 'id="dm-show-password"' in response.text
    assert "/js/account.js" in response.text
    assert response.headers["cache-control"] == "no-store"


def test_workspace_session_gate(client):
    response = client.get("/workspace")
    assert response.status_code == 200
    assert 'data-dm-auth="pending"' in response.text
    assert 'id="dm-session-gate"' in response.text
    assert response.headers["cache-control"] == "no-store"


def test_workspace_account_controls(client):
    response = client.get("/workspace")
    assert 'id="dm-account-dialog"' in response.text
    assert 'id="dm-workspace-select"' in response.text
    assert 'id="dm-create-form"' in response.text
    assert 'id="dm-edit-form"' in response.text
    assert 'id="dm-add-member-form"' in response.text
    assert 'id="dm-logout"' in response.text


@pytest.mark.parametrize(
    "path",
    [
        "/css/account.css",
        "/js/account.js",
        "/js/core/account-api.js",
        "/js/workspace-account.js",
    ],
)
def test_account_assets(client, path):
    response = client.get(path)
    assert response.status_code == 200
    assert response.content


def test_account_api_csrf_contract(client):
    source = client.get("/js/core/account-api.js").text
    assert "X-CSRF-Token" in source
    assert "devmind_csrf" in source
    assert 'credentials: "same-origin"' in source
    assert "localStorage" not in source


def test_account_frontend_has_no_raw_html_rendering(client):
    source = client.get("/js/workspace-account.js").text
    assert "innerHTML" not in source
    assert "textContent" in source


def test_account_page_security_headers(client):
    response = client.get("/auth")
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["X-Content-Type-Options"] == "nosniff"


def test_account_page_does_not_expose_secrets(client):
    response = client.get("/auth")
    assert "SECRET_KEY=" not in response.text
    assert "DATABASE_URL=" not in response.text
    assert "GEMINI_API_KEY=" not in response.text
