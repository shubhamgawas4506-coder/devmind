from backend.ai.retrieval.bm25 import (
    SearchDocument,
    search,
)


def document(
    content,
    path="main.py",
    symbol="",
    start=1,
    end=1,
    kind="module",
):
    return SearchDocument(
        chunk_id=f"{path}:{start}:{symbol}",
        path=path,
        symbol=symbol,
        kind=kind,
        start_line=start,
        end_line=end,
        content=content,
    )


def test_empty_corpus():
    assert search("authentication", []) == []


def test_empty_query():
    assert search("", [document("authentication")]) == []


def test_no_matching_terms():
    assert search("database", [document("print(1)")]) == []


def test_relevant_document_first():
    docs = [
        document("render dashboard", path="ui.py"),
        document("validate authentication token", path="auth.py"),
    ]

    result = search("authentication token", docs)

    assert result[0]["path"] == "auth.py"


def test_symbol_weighting():
    docs = [
        document(
            "validate token",
            path="a.py",
        ),
        document(
            "validate token",
            path="b.py",
            symbol="validate_token",
            kind="function",
        ),
    ]

    result = search("validate_token", docs)

    assert result[0]["symbol"] == "validate_token"


def test_camel_case_matching():
    docs = [
        document(
            "return True",
            symbol="validateAccessToken",
        ),
    ]

    assert search("access token", docs)


def test_filename_matching():
    docs = [
        document(
            "return True",
            path="authentication.py",
        ),
    ]

    assert search("authentication", docs)


def test_duplicate_overlap_suppression():
    docs = [
        document("authentication", start=1, end=20),
        document("authentication", start=2, end=19),
    ]

    assert len(search("authentication", docs)) == 1


def test_different_files_not_suppressed():
    docs = [
        document("authentication", path="a.py"),
        document("authentication", path="b.py"),
    ]

    assert len(search("authentication", docs)) == 2


def test_nonoverlapping_chunks_preserved():
    docs = [
        document("authentication", start=1, end=5),
        document("authentication", start=20, end=25),
    ]

    assert len(search("authentication", docs)) == 2


def test_result_limit():
    docs = [
        document(
            "authentication",
            path=f"file_{i}.py",
        )
        for i in range(20)
    ]

    assert len(search("authentication", docs)) == 5


def test_deterministic_ranking():
    docs = [
        document("authentication", path="a.py"),
        document("authentication", path="b.py"),
    ]

    assert search("authentication", docs) == search("authentication", reversed(docs))


def test_excerpt_line_boundary():
    docs = [
        document(
            "authentication\n" + "x" * 3000 + "\nreturn True",
            start=10,
            end=12,
        ),
    ]

    result = search("authentication", docs)[0]

    assert len(result["excerpt"]) <= 2400
    assert result["start_line"] == 10
    assert result["end_line"] == 11


def test_metadata_preserved():
    docs = [
        document(
            "authentication",
            symbol="validate_token",
            kind="function",
        ),
    ]

    result = search("authentication", docs)[0]

    assert result["symbol"] == "validate_token"
    assert result["kind"] == "function"
    assert result["chunk_id"]
    assert result["score"] > 0
