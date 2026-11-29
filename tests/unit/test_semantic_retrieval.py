import math

import pytest

from backend.ai.providers.contracts import ProviderError
from backend.ai.retrieval.bm25 import SearchDocument
from backend.ai.retrieval.semantic import (
    decode_vector,
    embedding_key,
    embedding_text,
    encode_vector,
    rank_vectors,
)


def vector(position=0):
    values = [0.0] * 384
    values[position] = 1.0
    return values


def document(path="main.py", start=1, end=10):
    return SearchDocument(
        chunk_id=f"{path}:{start}",
        path=path,
        symbol="validate_token",
        kind="function",
        start_line=start,
        end_line=end,
        content="def validate_token():\n    return True",
    )


def test_binary_size():
    assert len(encode_vector(vector())) == 1536


def test_vector_roundtrip():
    assert decode_vector(encode_vector(vector())) == pytest.approx(vector())


def test_normalization():
    values = [2.0] * 384
    result = decode_vector(encode_vector(values))

    assert math.sqrt(sum(value * value for value in result)) == pytest.approx(1.0)


@pytest.mark.parametrize(
    "values",
    [
        [1.0],
        [0.0] * 384,
        [float("nan")] * 384,
        [float("inf")] * 384,
        [True] * 384,
    ],
)
def test_invalid_vectors(values):
    with pytest.raises(ProviderError):
        encode_vector(values)


def test_invalid_binary():
    with pytest.raises(ValueError):
        decode_vector(b"invalid")


def test_semantic_ranking():
    candidates = [
        (document("ui.py"), encode_vector(vector(1))),
        (document("auth.py"), encode_vector(vector(0))),
    ]

    result = rank_vectors(vector(0), candidates)

    assert result[0]["path"] == "auth.py"
    assert result[0]["score"] == pytest.approx(1.0)


def test_corrupt_vector_skipped():
    assert (
        rank_vectors(
            vector(),
            [(document(), b"invalid")],
        )
        == []
    )


def test_overlap_suppression():
    candidates = [
        (
            document(start=1, end=20),
            encode_vector(vector()),
        ),
        (
            document(start=2, end=19),
            encode_vector(vector()),
        ),
    ]

    assert len(rank_vectors(vector(), candidates)) == 1


def test_result_limit():
    candidates = [
        (
            document(f"file{i}.py"),
            encode_vector(vector()),
        )
        for i in range(10)
    ]

    assert len(rank_vectors(vector(), candidates)) == 5


def test_embedding_text_metadata():
    result = embedding_text(document())

    assert "main.py" in result
    assert "validate_token" in result
    assert len(result) <= 1400


def test_model_fingerprint(tmp_path):
    from types import SimpleNamespace

    config = SimpleNamespace(hf_local_model_dir=tmp_path)

    model = tmp_path / "model.onnx"
    model.write_bytes(b"model-one")

    (tmp_path / "tokenizer.json").write_text("{}")

    first = embedding_key(config)

    assert first == embedding_key(config)

    model.write_bytes(b"model-two")

    assert first != embedding_key(config)
