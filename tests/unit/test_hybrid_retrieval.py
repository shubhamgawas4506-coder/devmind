import pytest

from backend.ai.retrieval.hybrid import (
    exact_symbol,
    fuse,
    is_test,
    wants_tests,
)


def hit(
    identifier,
    path="main.py",
    symbol="",
    score=1.0,
    start=1,
    end=5,
):
    return {
        "chunk_id": identifier,
        "path": path,
        "symbol": symbol,
        "kind": "function",
        "start_line": start,
        "end_line": end,
        "excerpt": "return True",
        "score": score,
    }


def test_empty_results():
    assert fuse("authentication", [], []) == []


def test_lexical_only():
    result = fuse("authentication", [hit("a")], [])
    assert result[0]["matched_by"] == ["lexical"]


def test_semantic_only():
    result = fuse("authentication", [], [hit("a", score=0.5)])
    assert result[0]["matched_by"] == ["semantic"]


def test_weak_semantic_rejected():
    assert fuse("unknown", [], [hit("a", score=0.22)]) == []


def test_threshold_boundary():
    assert fuse("question", [], [hit("a", score=0.30)])


def test_consensus_priority():
    lexical = [hit("a"), hit("b", path="auth.py")]
    semantic = [hit("b", path="auth.py", score=0.6)]

    result = fuse("authentication", lexical, semantic)

    assert result[0]["chunk_id"] == "b"
    assert result[0]["matched_by"] == ["lexical", "semantic"]


def test_exact_symbol_priority():
    lexical = [
        hit("a", path="a.py"),
        hit("b", path="b.py", symbol="validate_token"),
    ]

    result = fuse("validate_token", lexical, [])

    assert result[0]["chunk_id"] == "b"


def test_camel_case_symbol():
    assert exact_symbol("How does URLSafeSerializer work?", "URLSafeSerializer")


def test_no_substring_symbol_match():
    assert not exact_symbol("validation", "validate")


def test_source_preference():
    lexical = [
        hit("a", path="tests/test_auth.py"),
        hit("b", path="src/auth.py"),
    ]

    assert fuse("authentication", lexical, [])[0]["chunk_id"] == "b"


def test_test_preference():
    lexical = [
        hit("a", path="src/auth.py"),
        hit("b", path="tests/test_auth.py"),
    ]

    assert fuse("authentication tests", lexical, [])[0]["chunk_id"] == "b"


def test_overlap_suppression():
    lexical = [
        hit("a", start=1, end=20),
        hit("b", start=2, end=19),
    ]

    assert len(fuse("authentication", lexical, [])) == 1


def test_nonoverlapping_preserved():
    lexical = [
        hit("a", start=1, end=5),
        hit("b", start=10, end=15),
    ]

    assert len(fuse("authentication", lexical, [])) == 2


def test_duplicate_ids_not_counted_twice():
    item = hit("a")

    assert fuse("query", [item, item], []) == fuse("query", [item], [])


def test_result_limit():
    lexical = [hit(str(i), path=f"file{i}.py") for i in range(20)]

    assert len(fuse("query", lexical, [])) == 5


@pytest.mark.parametrize("score", [float("nan"), float("inf"), -1, 0])
def test_invalid_scores(score):
    assert fuse("query", [], [hit("a", score=score)]) == []


def test_metadata_preserved():
    item = hit("a", symbol="authenticate")

    result = fuse("authenticate", [item], [item])[0]

    assert result["excerpt"] == item["excerpt"]
    assert result["start_line"] == item["start_line"]
    assert result["lexical_score"] == 1.0
    assert result["semantic_score"] == 1.0


def test_input_not_mutated():
    item = hit("a")
    original = item.copy()

    fuse("query", [item], [])

    assert item == original


def test_test_detection():
    assert is_test("project/tests/auth.py")
    assert is_test("src/auth.test.ts")
    assert not is_test("src/auth.py")
    assert wants_tests("Show authentication tests")
    assert not wants_tests("Explain authentication")
