import pytest


@pytest.mark.parametrize(
    "brand",
    ["gemini", "mistral", "ollama", "openai", "huggingface", "groq"],
)
def test_provider_logo_asset(client, brand):
    response = client.get(f"/assets/icons/{brand}.svg")
    assert response.status_code == 200
    assert "<svg" in response.text


def test_all_provider_logos_on_landing(client):
    response = client.get("/")
    assert response.status_code == 200

    for brand in (
        "gemini",
        "mistral",
        "ollama",
        "openai",
        "huggingface",
        "groq",
    ):
        assert f"/assets/icons/{brand}.svg" in response.text
