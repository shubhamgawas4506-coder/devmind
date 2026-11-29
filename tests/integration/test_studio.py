import pytest


def test_studio_landing(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "Build better." in response.text
    assert "Think deeper." in response.text
    assert 'id="studio-final"' in response.text
    assert "/css/studio.css" in response.text
    assert "/js/studio.js" in response.text
    assert response.text.count('class="studio-trust"') == 1


def test_studio_workspace(client):
    response = client.get("/workspace")
    assert response.status_code == 200
    assert "/css/studio.css" in response.text
    assert "/js/studio.js" in response.text


@pytest.mark.parametrize(
    "path",
    [
        "/css/studio.css",
        "/js/studio.js",
    ],
)
def test_studio_assets(client, path):
    response = client.get(path)
    assert response.status_code == 200
    assert response.content


def test_studio_responsive_styles(client):
    response = client.get("/css/studio.css")
    assert response.status_code == 200
    assert "max-width: 520px" in response.text
    assert "max-width: 800px" in response.text
    assert "prefers-reduced-motion" in response.text
    assert "focus-visible" in response.text
