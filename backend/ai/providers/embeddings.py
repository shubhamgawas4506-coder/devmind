"""Validated hosted semantic embeddings."""

import math
import re
from time import perf_counter

from pydantic import BaseModel, ConfigDict, Field

from backend.ai.providers.contracts import ProviderError
from backend.ai.providers.transport import post_json
from backend.core.config import Settings

MAX_BATCH_SIZE = 8
MAX_TEXT_CHARS = 2000
MAX_TOTAL_CHARS = 12000
MAX_DIMENSIONS = 4096

HF_BASE = "https://router.huggingface.co/hf-inference/models"


class EmbeddingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    texts: list[str] = Field(
        min_length=1,
        max_length=MAX_BATCH_SIZE,
    )


class EmbeddingResult(BaseModel):
    provider: str = "huggingface"
    model: str
    dimensions: int
    vectors: list[list[float]]
    duration_ms: int


def normalize_vector(vector):
    if not isinstance(vector, list) or not vector or len(vector) > MAX_DIMENSIONS:
        raise ProviderError("huggingface", "invalid_embedding")

    values = []

    for value in vector:
        if type(value) not in {int, float}:
            raise ProviderError("huggingface", "invalid_embedding")

        try:
            value = float(value)
        except (ValueError, OverflowError):
            raise ProviderError("huggingface", "invalid_embedding") from None

        if not math.isfinite(value):
            raise ProviderError("huggingface", "invalid_embedding")

        values.append(value)

    scale = max(abs(value) for value in values)

    if scale == 0:
        raise ProviderError("huggingface", "zero_embedding")

    scaled = [value / scale for value in values]
    norm = math.sqrt(math.fsum(v * v for v in scaled))

    return [value / norm for value in scaled]


def cosine_similarity(left, right):
    if len(left) != len(right):
        raise ValueError("Embedding dimensions differ")

    first = normalize_vector(left)
    second = normalize_vector(right)

    similarity = math.fsum(a * b for a, b in zip(first, second, strict=True))

    return max(-1.0, min(1.0, similarity))


def embed_texts(
    request: EmbeddingRequest,
    config: Settings,
    *,
    transport=None,
) -> EmbeddingResult:

    provider = "huggingface"

    if not config.hf_enabled:
        raise ProviderError(provider, "provider_disabled")

    token = config.hf_token.get_secret_value().strip()
    model = config.hf_model.strip()

    if not token or not model:
        raise ProviderError(provider, "provider_not_configured")

    if not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9_.-]*/"
        r"[A-Za-z0-9][A-Za-z0-9_.-]*",
        model,
    ):
        raise ProviderError(provider, "invalid_model")

    texts = [text.strip() for text in request.texts]

    if any(not text for text in texts):
        raise ProviderError(provider, "empty_input")

    if (
        any(len(text) > MAX_TEXT_CHARS for text in texts)
        or sum(map(len, texts)) > MAX_TOTAL_CHARS
    ):
        raise ProviderError(provider, "input_limit_exceeded")

    start = perf_counter()

    data = post_json(
        provider,
        f"{HF_BASE}/{model}/pipeline/feature-extraction",
        {"Authorization": f"Bearer {token}"},
        {"inputs": texts},
        config.ai_timeout_seconds,
        transport=transport,
    )

    # A single input may return a flat vector.
    if (
        len(texts) == 1
        and isinstance(data, list)
        and data
        and type(data[0]) in {int, float}
    ):
        data = [data]

    if not isinstance(data, list) or len(data) != len(texts):
        raise ProviderError(provider, "invalid_response")

    vectors = [normalize_vector(vector) for vector in data]

    dimensions = len(vectors[0])

    if any(len(vector) != dimensions for vector in vectors):
        raise ProviderError(provider, "dimension_mismatch")

    if model == "sentence-transformers/all-MiniLM-L6-v2" and dimensions != 384:
        raise ProviderError(provider, "dimension_mismatch")

    return EmbeddingResult(
        model=model,
        dimensions=dimensions,
        vectors=vectors,
        duration_ms=round((perf_counter() - start) * 1000),
    )


def embed_configured(
    request: EmbeddingRequest,
    config: Settings,
    *,
    allow_cloud: bool = False,
) -> EmbeddingResult:
    """Prefer local embeddings; never silently send text to cloud."""

    if config.hf_local_enabled:
        from backend.ai.providers.local_embeddings import embed_local

        return embed_local(request, config)

    if not allow_cloud:
        raise ProviderError("huggingface", "cloud_consent_required")

    return embed_texts(request, config)
