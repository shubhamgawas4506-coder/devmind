from backend.ai.retrieval.dependency_context import (
    related_paths,
    select_context,
)


def edge(source, target, line=1):
    return {
        "source": source,
        "target": target,
        "line": line,
    }


def source(path, chunk_id="seed"):
    return {
        "path": path,
        "chunk_id": chunk_id,
        "start_line": 1,
        "end_line": 2,
        "excerpt": "first\\nsecond",
        "symbol": "example",
        "kind": "function",
        "score": 1.0,
    }


def test_outgoing_dependency():
    result = related_paths(
        {"edges": [edge("a.py", "b.py")]},
        [source("a.py")],
        "implementation",
    )
    assert result[0]["path"] == "b.py"
    assert result[0]["relationship"] == "imports"


def test_incoming_dependency():
    result = related_paths(
        {"edges": [edge("b.py", "a.py")]},
        [source("a.py")],
        "implementation",
    )
    assert result[0]["relationship"] == "imported_by"


def test_depth_limit():
    result = related_paths(
        {
            "edges": [
                edge("a.py", "b.py"),
                edge("b.py", "c.py"),
                edge("c.py", "d.py"),
            ]
        },
        [source("a.py")],
        "implementation",
    )
    assert [item["path"] for item in result] == ["b.py", "c.py"]


def test_cycle_protection():
    result = related_paths(
        {
            "edges": [
                edge("a.py", "b.py"),
                edge("b.py", "a.py"),
            ]
        },
        [source("a.py")],
        "implementation",
    )
    assert len(result) == 1


def test_path_limit():
    result = related_paths(
        {"edges": [edge("a.py", f"module{i}.py") for i in range(50)]},
        [source("a.py")],
        "implementation",
    )
    assert len(result) == 12


def test_test_file_filter():
    graph = {"edges": [edge("a.py", "tests/test_a.py")]}
    assert related_paths(graph, [source("a.py")], "implementation") == []

    assert len(related_paths(graph, [source("a.py")], "show tests")) == 1


def test_missing_graph():
    assert related_paths(None, [source("a.py")], "implementation") == []


def test_invalid_edges():
    assert (
        related_paths(
            {"edges": [None, {}, edge("a.py", "b.py", -1)]},
            [source("a.py")],
            "implementation",
        )
        == []
    )


def test_supporting_context():
    primary = [source("a.py")]

    relationships = related_paths(
        {"edges": [edge("a.py", "b.py")]},
        primary,
        "implementation",
    )

    result = select_context(
        [source("b.py", "support")],
        relationships,
        primary,
    )

    assert result[0]["context_role"] == "supporting_dependency"
    assert result[0]["related_to"] == "a.py"


def test_duplicate_context():
    primary = [source("a.py")]

    relationships = related_paths(
        {"edges": [edge("a.py", "b.py")]},
        primary,
        "implementation",
    )

    result = select_context(
        [
            source("b.py", "one"),
            source("b.py", "two"),
        ],
        relationships,
        primary,
    )

    assert len(result) == 1


def test_context_budget():
    primary = [source("a.py")]

    relationships = related_paths(
        {"edges": [edge("a.py", f"module{i}.py") for i in range(10)]},
        primary,
        "implementation",
    )

    matches = [
        {
            **source(f"module{i}.py", str(i)),
            "excerpt": "x" * 4000,
        }
        for i in range(10)
    ]

    result = select_context(
        matches,
        relationships,
        primary,
    )

    assert len(result) <= 3
    assert sum(len(item["excerpt"]) for item in result) <= 3600


def test_unrelated_matches_rejected():
    assert (
        select_context(
            [source("unrelated.py")],
            [],
            [source("a.py")],
        )
        == []
    )


def test_multiline_citation_range():
    primary = [source("a.py")]

    relationships = related_paths(
        {"edges": [edge("a.py", "b.py")]},
        primary,
        "implementation",
    )

    match = {
        **source("b.py", "support"),
        "start_line": 20,
        "end_line": 30,
        "excerpt": "\n".join(["first", "second", "third"]),
    }

    result = select_context([match], relationships, primary)

    assert result[0]["start_line"] == 20
    assert result[0]["end_line"] == 22


def test_truncated_citation_range():
    primary = [source("a.py")]

    relationships = related_paths(
        {"edges": [edge("a.py", "b.py")]},
        primary,
        "implementation",
    )

    match = {
        **source("b.py", "support"),
        "start_line": 10,
        "end_line": 1000,
        "excerpt": ("abcdefghij" + chr(10)) * 500,
    }

    result = select_context([match], relationships, primary)[0]

    assert len(result["excerpt"]) <= 1200
    assert result["end_line"] == (10 + result["excerpt"].count(chr(10)))
