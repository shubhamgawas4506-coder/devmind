from hashlib import sha256
from math import fsum, isfinite
from struct import pack, unpack

from backend.ai.providers.contracts import ProviderError
from backend.ai.providers.embeddings import normalize_vector
from backend.ai.retrieval.bm25 import overlaps

DIMENSIONS = 384
VECTOR_BYTES = DIMENSIONS * 4
SEMANTIC_VERSION = "minilm-code-v1"
MAX_RESULTS = 5


def encode_vector(vector):
    if len(vector) != DIMENSIONS:
        raise ProviderError(
            "huggingface",
            "dimension_mismatch",
        )

    values = normalize_vector(vector)

    return pack("<384f", *values)


def decode_vector(data):
    if len(data) != VECTOR_BYTES:
        raise ValueError("Invalid vector size")

    values = list(unpack("<384f", data))

    if not all(isfinite(value) for value in values):
        raise ValueError("Invalid vector values")

    return normalize_vector(values)


def embedding_text(document):
    return (
        f"File: {document.path[:250]}\n"
        f"Symbol: {document.symbol[:250]}\n"
        f"Kind: {document.kind}\n"
        f"{document.content[:850]}"
    )[:1400]


def embedding_key(config):
    digest = sha256(SEMANTIC_VERSION.encode("ascii"))

    for name in ("model.onnx", "tokenizer.json"):
        path = config.hf_local_model_dir / name

        digest.update(name.encode("ascii"))

        with path.open("rb") as stream:
            while block := stream.read(1024 * 1024):
                digest.update(block)

    return digest.hexdigest()


def rank_vectors(question_vector, candidates, limit=5):
    query = decode_vector(encode_vector(question_vector))

    ranked = []

    for document, data in candidates:
        try:
            vector = decode_vector(data)
        except (ValueError, ProviderError):
            continue

        score = fsum(a * b for a, b in zip(query, vector, strict=True))

        score = max(-1.0, min(1.0, score))

        if score > 0:
            ranked.append((score, document))

    ranked.sort(
        key=lambda item: (
            -item[0],
            item[1].path,
            item[1].start_line,
            item[1].chunk_id,
        )
    )

    selected = []
    results = []

    for score, document in ranked:
        if any(overlaps(document, previous) for previous in selected):
            continue

        excerpt = document.content[:2400]

        results.append(
            {
                "chunk_id": document.chunk_id,
                "path": document.path,
                "symbol": document.symbol,
                "kind": document.kind,
                "start_line": document.start_line,
                "end_line": min(
                    document.end_line,
                    document.start_line + excerpt.count("\n"),
                ),
                "excerpt": excerpt,
                "score": round(score, 6),
            }
        )

        selected.append(document)

        if len(results) >= max(1, min(limit, 20)):
            break

    return results
