import pytest


def test_signature_hero(client):
    response = client.get("/")
    assert response.status_code == 200
    assert 'id="signature-hero"' in response.text
    assert 'id="layer-object"' in response.text
    assert '<span class="headline-heavy">Build better.</span>' in response.text
    assert '<span class="headline-editorial">Think deeper.</span>' in response.text
    assert 'id="studio-final"' in response.text


def test_signature_workspace(client):
    response = client.get("/workspace")
    assert response.status_code == 200
    assert "signature.css" in response.text
    assert "signature-mark" in response.text


@pytest.mark.parametrize(
    "path",
    [
        "/css/signature.css",
        "/js/signature.js",
        "/assets/icons/devmind.svg",
        "/assets/icons/gemini.svg",
        "/assets/icons/mistral.svg",
        "/assets/icons/ollama.svg",
        "/assets/icons/favicon.svg",
    ],
)
def test_signature_assets(client, path):
    response = client.get(path)
    assert response.status_code == 200
    assert response.content
