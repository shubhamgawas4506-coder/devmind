def test_six_provider_cards(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "dm-six-provider-grid" in response.text
    assert response.text.count("dm-extra-provider") == 3

    for brand in ("openai", "huggingface", "groq"):
        assert f"dm-provider-{brand}" in response.text


def test_groq_orange_logo(client):
    response = client.get("/assets/icons/groq.svg")
    assert response.status_code == 200
    assert "#F55036" in response.text
