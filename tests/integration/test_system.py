def test_health(client):
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "healthy"


def test_versioned_health(client):
    response = client.get("/api/v1/system/health")

    assert response.status_code == 200
    assert response.json()["version"] == "1.0.0"


def test_providers(client):
    response = client.get("/api/v1/system/providers")

    assert response.status_code == 200

    names = {provider["name"] for provider in response.json()["providers"]}

    assert names == {
        "Gemini",
        "Mistral",
        "Ollama",
        "Groq",
        "OpenAI GPT-OSS",
        "Hugging Face",
        "Static Analysis",
    }


def test_landing_page(client):
    response = client.get("/")

    assert response.status_code == 200
    assert "DevMind" in response.text


def test_static_css(client):
    response = client.get("/css/foundation.css")
    assert response.status_code == 200


def test_static_javascript(client):
    response = client.get("/js/foundation.js")
    assert response.status_code == 200


def test_unknown_endpoint(client):
    response = client.get("/api/v1/unknown")

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "HTTP_404"


def test_request_id(client):
    response = client.get("/health")
    assert len(response.headers["X-Request-ID"]) == 32


def test_request_ids_are_unique(client):
    first = client.get("/health")
    second = client.get("/health")

    assert first.headers["X-Request-ID"] != second.headers["X-Request-ID"]


def test_provider_capabilities(client):
    response = client.get("/api/v1/system/providers")
    assert response.status_code == 200

    providers = {item["id"]: item for item in response.json()["providers"]}

    assert providers["static"]["status"] == "available"
    assert providers["huggingface"]["capability"] == "embeddings"
    assert providers["openai"]["type"] == "cloud_via_groq"


def test_provider_status_has_no_credentials(client):
    response = client.get("/api/v1/system/providers")

    for item in response.json()["providers"]:
        assert set(item) == {
            "id",
            "name",
            "type",
            "configured",
            "enabled",
            "model",
            "status",
            "capability",
        }
