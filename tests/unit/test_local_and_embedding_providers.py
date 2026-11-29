import json
import math

import httpx
import pytest

from backend.ai.providers.contracts import (
    GenerationRequest,
    ProviderError,
)
from backend.ai.providers.embeddings import (
    EmbeddingRequest,
    cosine_similarity,
    embed_texts,
    normalize_vector,
)
from backend.ai.providers.ollama import (
    LOCAL_SLOTS,
    generate_local,
    local_endpoint,
)
from backend.core.config import Settings


def config(**updates):
    defaults = {
        "secret_key": "x" * 40,
        "ollama_enabled": True,
        "ollama_model": "qwen2.5:1.5b",
        "ollama_base_url": "http://localhost:11434",
        "hf_enabled": True,
        "hf_token": "test-hf-token",
        "hf_model": "test/embedding-model",
    }

    defaults.update(updates)

    return Settings(_env_file=None, **defaults)


def local_request():
    return GenerationRequest(
        prompt="Say READY.",
        max_tokens=64,
    )


def local_response():
    return {
        "done": True,
        "done_reason": "stop",
        "message": {"content": "READY"},
        "prompt_eval_count": 10,
        "eval_count": 2,
    }


def test_ollama_real_request_contract():
    def handler(req):
        assert str(req.url) == ("http://127.0.0.1:11434/api/chat")

        data = json.loads(req.content)

        assert data["model"] == "qwen2.5:1.5b"
        assert data["stream"] is False
        assert data["keep_alive"] == 0
        assert data["options"]["num_ctx"] == 2048
        assert data["options"]["num_predict"] == 64
        assert data["options"]["num_thread"] == 2
        assert "Authorization" not in req.headers

        return httpx.Response(200, json=local_response())

    result = generate_local(
        local_request(),
        config(),
        transport=httpx.MockTransport(handler),
    )

    assert result.text == "READY"
    assert result.provider == "ollama"
    assert result.input_tokens == 10


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com",
        "http://192.168.1.1:11434",
        "http://localhost:1234",
        "http://localhost:11434/something",
        "http://localhost:11434?query=test",
        "http://user:password@localhost:11434",
        "http://localhost:11434#fragment",
    ],
)
def test_ollama_rejects_unsafe_endpoint(url):
    with pytest.raises(ProviderError):
        local_endpoint(url)


def test_ollama_disabled():
    with pytest.raises(ProviderError) as caught:
        generate_local(
            local_request(),
            config(ollama_enabled=False),
        )

    assert caught.value.code == "provider_disabled"


def test_ollama_busy():
    assert LOCAL_SLOTS.acquire(blocking=False)

    try:
        with pytest.raises(ProviderError) as caught:
            generate_local(local_request(), config())

        assert caught.value.code == "local_busy"

    finally:
        LOCAL_SLOTS.release()


def test_ollama_input_limit():
    with pytest.raises(ProviderError):
        generate_local(
            GenerationRequest(
                prompt="x" * 7000,
                max_tokens=64,
            ),
            config(),
        )


def test_ollama_output_limit():
    with pytest.raises(ProviderError):
        generate_local(
            GenerationRequest(
                prompt="test",
                max_tokens=1024,
            ),
            config(),
        )


def test_ollama_releases_slot_after_failure():
    with pytest.raises(ProviderError):
        generate_local(
            local_request(),
            config(),
            transport=httpx.MockTransport(lambda req: httpx.Response(500)),
        )

    assert LOCAL_SLOTS.acquire(blocking=False)
    LOCAL_SLOTS.release()


@pytest.mark.parametrize(
    "payload",
    [
        [],
        {},
        {"done": False},
        {"done": True, "message": {}},
        {
            "done": True,
            "done_reason": "length",
            "message": {"content": "partial"},
        },
    ],
)
def test_ollama_invalid_response(payload):
    with pytest.raises(ProviderError):
        generate_local(
            local_request(),
            config(),
            transport=httpx.MockTransport(
                lambda req: httpx.Response(200, json=payload)
            ),
        )


def test_huggingface_batch():
    def handler(req):
        assert req.url.host == "router.huggingface.co"
        assert req.url.path.endswith(
            "/test/embedding-model/pipeline/feature-extraction"
        )

        assert req.headers["Authorization"] == ("Bearer test-hf-token")

        assert json.loads(req.content)["inputs"] == ["first", "second"]

        return httpx.Response(200, json=[[3, 4], [0, 5]])

    result = embed_texts(
        EmbeddingRequest(texts=["first", "second"]),
        config(),
        transport=httpx.MockTransport(handler),
    )

    assert result.dimensions == 2
    assert result.vectors[0] == pytest.approx([0.6, 0.8])
    assert result.vectors[1] == [0.0, 1.0]


def test_huggingface_single_flat_vector():
    result = embed_texts(
        EmbeddingRequest(texts=["example"]),
        config(),
        transport=httpx.MockTransport(lambda req: httpx.Response(200, json=[3, 4])),
    )

    assert result.dimensions == 2
    assert len(result.vectors) == 1


@pytest.mark.parametrize(
    "vector",
    [
        [],
        [0, 0],
        [True, False],
        ["1", "2"],
        [float("nan"), 1],
        [float("inf"), 1],
        [[1], [2]],
    ],
)
def test_invalid_vectors(vector):
    with pytest.raises(ProviderError):
        normalize_vector(vector)


def test_vector_normalization():
    vector = normalize_vector([2, 3, 4])

    assert math.sqrt(sum(value * value for value in vector)) == pytest.approx(1.0)


def test_cosine_similarity():
    assert cosine_similarity([1, 0], [1, 0]) == pytest.approx(1.0)

    assert cosine_similarity([1, 0], [0, 1]) == pytest.approx(0.0)

    assert cosine_similarity([1, 0], [-1, 0]) == pytest.approx(-1.0)


def test_dimension_mismatch():
    with pytest.raises(ValueError):
        cosine_similarity([1, 2], [1, 2, 3])


def test_embedding_response_dimensions():
    with pytest.raises(ProviderError):
        embed_texts(
            EmbeddingRequest(texts=["first", "second"]),
            config(),
            transport=httpx.MockTransport(
                lambda req: httpx.Response(200, json=[[1, 2], [1, 2, 3]])
            ),
        )


def test_embedding_disabled():
    with pytest.raises(ProviderError):
        embed_texts(
            EmbeddingRequest(texts=["test"]),
            config(hf_enabled=False),
        )


def test_embedding_requires_token():
    with pytest.raises(ProviderError):
        embed_texts(
            EmbeddingRequest(texts=["test"]),
            config(hf_token=""),
        )


def test_embedding_rejects_blank_input():
    with pytest.raises(ProviderError):
        embed_texts(
            EmbeddingRequest(texts=[" "]),
            config(),
        )


def test_embedding_rejects_oversized_input():
    with pytest.raises(ProviderError):
        embed_texts(
            EmbeddingRequest(texts=["x" * 3000]),
            config(),
        )


def test_embedding_rejects_invalid_model():
    with pytest.raises(ProviderError):
        embed_texts(
            EmbeddingRequest(texts=["test"]),
            config(hf_model="../../invalid"),
        )


def test_minilm_dimensions():
    with pytest.raises(ProviderError):
        embed_texts(
            EmbeddingRequest(texts=["test"]),
            config(hf_model="sentence-transformers/all-MiniLM-L6-v2"),
            transport=httpx.MockTransport(
                lambda req: httpx.Response(200, json=[[1, 2]])
            ),
        )
