import json

import httpx
import pytest

from backend.ai.providers.cloud import generate_cloud
from backend.ai.providers.contracts import (
    GenerationRequest,
    ProviderError,
)
from backend.core.config import Settings


def config(**overrides):
    values = {
        "secret_key": "x" * 40,
        "ai_provider": "auto",
        "gemini_api_key": "gemini-test-secret",
        "gemini_model": "gemini-test",
        "mistral_api_key": "mistral-test-secret",
        "mistral_model": "mistral-test",
        "groq_enabled": True,
        "groq_api_key": "groq-test-secret",
        "groq_model": "groq-test",
        "openai_enabled": True,
        "openai_model": "openai/gpt-oss-120b",
        "ai_max_input_chars": 24000,
        "ai_max_output_tokens": 2048,
    }

    values.update(overrides)

    return Settings(_env_file=None, **values)


def request():
    return GenerationRequest(
        prompt="Explain binary search.",
        system_prompt="Be concise.",
        max_tokens=512,
    )


def chat_response():
    return {
        "choices": [
            {
                "message": {"content": "Binary search halves the range."},
                "finish_reason": "stop",
            }
        ],
        "usage": {
            "prompt_tokens": 12,
            "completion_tokens": 8,
        },
    }


@pytest.mark.parametrize(
    "provider,host,key",
    [
        ("mistral", "api.mistral.ai", "mistral-test-secret"),
        ("groq", "api.groq.com", "groq-test-secret"),
        ("openai", "api.groq.com", "groq-test-secret"),
    ],
)
def test_chat_provider_request(provider, host, key):
    def handler(req):
        assert req.method == "POST"
        assert req.url.host == host
        assert req.headers["Authorization"] == f"Bearer {key}"

        payload = json.loads(req.content)

        assert payload["messages"][0]["role"] == "system"
        assert payload["messages"][1]["role"] == "user"
        assert payload["stream"] is False

        if provider == "mistral":
            assert payload["max_tokens"] == 512
        else:
            assert payload["max_completion_tokens"] == 512

        if provider == "openai":
            assert payload["model"] == "openai/gpt-oss-120b"

        return httpx.Response(200, json=chat_response())

    result = generate_cloud(
        provider,
        request(),
        config(),
        transport=httpx.MockTransport(handler),
    )

    assert result.provider == provider
    assert result.input_tokens == 12
    assert result.output_tokens == 8
    assert result.duration_ms >= 0
    assert "Binary search" in result.text


def test_gemini_request():
    def handler(req):
        assert req.url.host == "generativelanguage.googleapis.com"
        assert req.url.path.endswith("/gemini-test:generateContent")
        assert req.headers["x-goog-api-key"] == "gemini-test-secret"
        assert "gemini-test-secret" not in str(req.url)

        payload = json.loads(req.content)

        assert payload["systemInstruction"]["parts"][0]["text"]
        assert payload["generationConfig"]["maxOutputTokens"] == 512

        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {"text": "Private reasoning", "thought": True},
                                {"text": "Binary search is logarithmic."},
                            ]
                        },
                        "finishReason": "STOP",
                    }
                ],
                "usageMetadata": {
                    "promptTokenCount": 10,
                    "candidatesTokenCount": 6,
                },
            },
        )

    result = generate_cloud(
        "gemini",
        request(),
        config(),
        transport=httpx.MockTransport(handler),
    )

    assert result.provider == "gemini"
    assert result.input_tokens == 10
    assert result.output_tokens == 6
    assert "Private reasoning" not in result.text


@pytest.mark.parametrize(
    "status,code,retryable",
    [
        (400, "invalid_provider_request", False),
        (401, "authentication_failed", False),
        (402, "billing_required", False),
        (403, "access_denied", False),
        (404, "model_or_endpoint_unavailable", False),
        (408, "timeout", True),
        (429, "rate_limited", True),
        (500, "provider_unavailable", True),
        (503, "provider_unavailable", True),
        (504, "timeout", True),
    ],
)
def test_provider_http_errors(status, code, retryable):
    def handler(req):
        return httpx.Response(
            status,
            json={"error": "private-provider-error"},
        )

    with pytest.raises(ProviderError) as caught:
        generate_cloud(
            "groq",
            request(),
            config(),
            transport=httpx.MockTransport(handler),
        )

    assert caught.value.code == code
    assert caught.value.retryable == retryable
    assert "private-provider-error" not in str(caught.value)


def test_network_error():
    def handler(req):
        raise httpx.ConnectError(
            "private connection details",
            request=req,
        )

    with pytest.raises(ProviderError) as caught:
        generate_cloud(
            "groq",
            request(),
            config(),
            transport=httpx.MockTransport(handler),
        )

    assert caught.value.code == "network_error"
    assert "private" not in str(caught.value)


def test_timeout():
    def handler(req):
        raise httpx.ReadTimeout("timeout", request=req)

    with pytest.raises(ProviderError) as caught:
        generate_cloud(
            "groq",
            request(),
            config(),
            transport=httpx.MockTransport(handler),
        )

    assert caught.value.code == "timeout"


def test_invalid_json():
    with pytest.raises(ProviderError) as caught:
        generate_cloud(
            "groq",
            request(),
            config(),
            transport=httpx.MockTransport(
                lambda req: httpx.Response(200, text="not-json")
            ),
        )

    assert caught.value.code == "invalid_response"


def test_invalid_schema():
    with pytest.raises(ProviderError) as caught:
        generate_cloud(
            "groq",
            request(),
            config(),
            transport=httpx.MockTransport(lambda req: httpx.Response(200, json={})),
        )

    assert caught.value.code == "invalid_response"


def test_empty_response():
    data = chat_response()
    data["choices"][0]["message"]["content"] = " "

    with pytest.raises(ProviderError) as caught:
        generate_cloud(
            "groq",
            request(),
            config(),
            transport=httpx.MockTransport(lambda req: httpx.Response(200, json=data)),
        )

    assert caught.value.code == "empty_response"


def test_disabled_provider():
    with pytest.raises(ProviderError) as caught:
        generate_cloud(
            "groq",
            request(),
            config(groq_enabled=False),
        )

    assert caught.value.code == "provider_disabled"


def test_missing_credentials():
    with pytest.raises(ProviderError) as caught:
        generate_cloud(
            "groq",
            request(),
            config(groq_api_key=""),
        )

    assert caught.value.code == "provider_not_configured"


def test_input_limit():
    with pytest.raises(ProviderError) as caught:
        generate_cloud(
            "groq",
            GenerationRequest(prompt="x" * 25000),
            config(),
        )

    assert caught.value.code == "input_limit_exceeded"


def test_output_limit():
    with pytest.raises(ProviderError) as caught:
        generate_cloud(
            "groq",
            GenerationRequest(prompt="test", max_tokens=4096),
            config(),
        )

    assert caught.value.code == "output_limit_exceeded"


def test_response_size_limit():
    with pytest.raises(ProviderError) as caught:
        generate_cloud(
            "groq",
            request(),
            config(),
            transport=httpx.MockTransport(
                lambda req: httpx.Response(200, content=b"x" * (3 * 1024 * 1024))
            ),
        )

    assert caught.value.code == "response_limit_exceeded"


def test_redirect_not_followed():
    calls = []

    def handler(req):
        calls.append(req.url)

        return httpx.Response(
            307,
            headers={"Location": "https://example.com"},
        )

    with pytest.raises(ProviderError):
        generate_cloud(
            "groq",
            request(),
            config(),
            transport=httpx.MockTransport(handler),
        )

    assert len(calls) == 1


def test_missing_usage_not_fabricated():
    data = chat_response()
    del data["usage"]

    result = generate_cloud(
        "groq",
        request(),
        config(),
        transport=httpx.MockTransport(lambda req: httpx.Response(200, json=data)),
    )

    assert result.input_tokens is None
    assert result.output_tokens is None


def test_truncated_response():
    data = chat_response()
    data["choices"][0]["finish_reason"] = "length"

    with pytest.raises(ProviderError) as caught:
        generate_cloud(
            "groq",
            request(),
            config(),
            transport=httpx.MockTransport(lambda req: httpx.Response(200, json=data)),
        )

    assert caught.value.code == "output_truncated"


def test_gemini_blocked_response():
    with pytest.raises(ProviderError) as caught:
        generate_cloud(
            "gemini",
            request(),
            config(),
            transport=httpx.MockTransport(
                lambda req: httpx.Response(
                    200, json={"promptFeedback": {"blockReason": "SAFETY"}}
                )
            ),
        )

    assert caught.value.code == "response_blocked"


def test_invalid_gemini_model():
    with pytest.raises(ProviderError) as caught:
        generate_cloud(
            "gemini",
            request(),
            config(gemini_model="../../invalid"),
        )

    assert caught.value.code == "invalid_model"


def test_unsupported_cloud_provider():
    with pytest.raises(ProviderError) as caught:
        generate_cloud(
            "ollama",
            request(),
            config(),
        )

    assert caught.value.code == "unsupported_provider"
