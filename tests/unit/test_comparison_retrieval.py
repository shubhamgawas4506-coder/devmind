import pytest

from backend.ai.retrieval.bm25 import SearchDocument, search
from backend.ai.retrieval.hybrid import fuse
from backend.ai.retrieval.symbol_policy import (
    balanced_comparison_order,
    comparison_targets,
)


@pytest.mark.parametrize(
    "question,expected",
    [
        (
            "Compare Signer and TimestampSigner",
            ("Signer", "TimestampSigner"),
        ),
        (
            "Signer vs TimestampSigner",
            ("Signer", "TimestampSigner"),
        ),
        (
            "Signer versus TimestampSigner",
            ("Signer", "TimestampSigner"),
        ),
        (
            "Difference between Signer and TimestampSigner",
            ("Signer", "TimestampSigner"),
        ),
        (
            "What is the difference between Signer and TimestampSigner?",
            ("Signer", "TimestampSigner"),
        ),
        (
            "Compare `Signer.sign` and `Signer.unsign`",
            ("Signer.sign", "Signer.unsign"),
        ),
        (
            "Compare Alpha, Beta and Gamma",
            ("Alpha", "Beta", "Gamma"),
        ),
        (
            "Compare Alpha with Beta",
            ("Alpha", "Beta"),
        ),
        ("Explain Signer", ()),
        ("Compare Signer", ()),
        ("Compare Alpha and Alpha", ()),
        ("Compare these two implementations", ()),
    ],
)
def test_comparison_targets(question, expected):
    assert comparison_targets(question) == expected


def candidate(identifier, symbol, score=1.0, start=1):
    return {
        "chunk_id": identifier,
        "symbol": symbol,
        "path": f"src/{symbol}.py",
        "kind": "class",
        "start_line": start,
        "end_line": start + 4,
        "excerpt": f"class {symbol}: pass",
        "score": score,
    }


def crowded_candidates():
    return [
        candidate(
            f"timestamp-{i}",
            "TimestampSigner",
            score=20 - i,
            start=i * 10 + 1,
        )
        for i in range(10)
    ] + [candidate("signer", "Signer", score=0.5)]


def test_balanced_order():
    ranked = crowded_candidates()

    result = balanced_comparison_order(
        "Compare Signer and TimestampSigner",
        ranked,
        lambda item: item["symbol"],
    )

    assert [item["symbol"] for item in result[:2]] == [
        "Signer",
        "TimestampSigner",
    ]


def test_no_mutation():
    ranked = crowded_candidates()
    original = [dict(item) for item in ranked]

    balanced_comparison_order(
        "Compare Signer and TimestampSigner",
        ranked,
        lambda item: item["symbol"],
    )

    assert ranked == original


def test_missing_target_not_fabricated():
    ranked = crowded_candidates()

    result = balanced_comparison_order(
        "Compare MissingClass and TimestampSigner",
        ranked,
        lambda item: item["symbol"],
    )

    assert len(result) == len(ranked)
    assert all(item["symbol"] != "MissingClass" for item in result)


def test_noncomparison_unchanged():
    ranked = crowded_candidates()

    result = balanced_comparison_order(
        "Explain TimestampSigner",
        ranked,
        lambda item: item["symbol"],
    )

    assert result == ranked


def test_bm25_balanced_comparison():
    documents = [
        SearchDocument(
            f"timestamp-{i}",
            "src/timed.py",
            "TimestampSigner",
            "class",
            i * 10 + 1,
            i * 10 + 5,
            "TimestampSigner Signer signing " * 20,
        )
        for i in range(10)
    ]

    documents.append(
        SearchDocument(
            "signer",
            "src/signer.py",
            "Signer",
            "class",
            1,
            5,
            "class Signer: pass",
        )
    )

    result = search(
        "Compare Signer and TimestampSigner",
        documents,
        limit=5,
    )

    assert result[0]["symbol"] == "Signer"
    assert result[1]["symbol"] == "TimestampSigner"
    assert len(result) <= 5


def test_hybrid_balanced_comparison():
    result = fuse(
        "Compare Signer and TimestampSigner",
        crowded_candidates(),
        [],
    )

    assert result[0]["symbol"] == "Signer"
    assert result[1]["symbol"] == "TimestampSigner"
    assert len(result) <= 5


def test_hybrid_no_duplicate_chunks():
    candidates = crowded_candidates()

    result = fuse(
        "Compare Signer and TimestampSigner",
        candidates,
        candidates,
    )

    ids = [item["chunk_id"] for item in result]

    assert len(ids) == len(set(ids))


def test_three_target_comparison():
    candidates = [
        candidate("a", "Alpha"),
        candidate("b", "Beta"),
        candidate("c", "Gamma"),
    ]

    result = fuse(
        "Compare Alpha, Beta and Gamma",
        candidates,
        [],
    )

    assert {item["symbol"] for item in result} == {"Alpha", "Beta", "Gamma"}


def test_qualified_comparison():
    candidates = [
        candidate("a", "Signer.sign"),
        candidate("b", "TimestampSigner.sign"),
        candidate("c", "Other.sign"),
    ]

    result = fuse(
        "Compare Signer.sign and TimestampSigner.sign",
        candidates,
        [],
    )

    assert [item["symbol"] for item in result[:2]] == [
        "Signer.sign",
        "TimestampSigner.sign",
    ]


def test_hybrid_result_limit():
    result = fuse(
        "Compare Signer and TimestampSigner",
        crowded_candidates(),
        [],
        limit=2,
    )

    assert len(result) == 2
    assert {item["symbol"] for item in result} == {"Signer", "TimestampSigner"}


def test_comparison_distributes_remaining_evidence():
    ranked = [
        candidate("a1", "Alpha", start=1),
        candidate("a2", "Alpha", start=11),
        candidate("a3", "Alpha", start=21),
        candidate("a4", "Alpha", start=31),
        candidate("b1", "Beta", start=1),
        candidate("b2", "Beta", start=11),
        candidate("b3", "Beta", start=21),
    ]

    result = balanced_comparison_order(
        "Compare Alpha and Beta",
        ranked,
        lambda item: item["symbol"],
    )

    assert [item["symbol"] for item in result[:5]] == [
        "Alpha",
        "Beta",
        "Alpha",
        "Beta",
        "Alpha",
    ]


def test_comparison_keeps_unmatched_candidates():
    ranked = [
        candidate("a", "Alpha"),
        candidate("b", "Beta"),
        candidate("c", "Gamma"),
    ]

    result = balanced_comparison_order(
        "Compare Alpha and Beta",
        ranked,
        lambda item: item["symbol"],
    )

    assert result == ranked
