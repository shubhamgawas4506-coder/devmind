from backend.ai.retrieval.bm25 import SearchDocument
from backend.ai.retrieval.symbol_context import (
    related_symbols,
    select_symbol_context,
)


def fixture():
    graph = {
        "status": "completed",
        "symbols": [
            {
                "id": "main.run",
                "path": "main.py",
                "symbol": "run",
                "line": 1,
            },
            {
                "id": "helper.verify",
                "path": "helper.py",
                "symbol": "verify",
                "line": 10,
            },
            {
                "id": "app.start",
                "path": "app.py",
                "symbol": "start",
                "line": 1,
            },
        ],
        "edges": [
            {
                "source": "main.run",
                "target": "helper.verify",
                "relationship": "calls",
                "line": 2,
            },
            {
                "source": "app.start",
                "target": "main.run",
                "relationship": "calls",
                "line": 4,
            },
        ],
    }

    primary = [
        {
            "path": "main.py",
            "symbol": "run",
            "chunk_id": "primary",
        }
    ]

    return graph, primary


def test_callee():
    graph, primary = fixture()
    result = related_symbols(graph, primary, "run")

    assert result[0]["symbol_id"] == "helper.verify"
    assert result[0]["relationship"] == "callee"


def test_caller():
    graph, primary = fixture()
    result = related_symbols(graph, primary, "who calls run")

    assert result[0]["symbol_id"] == "app.start"
    assert result[0]["relationship"] == "caller"


def test_evidence():
    graph, primary = fixture()
    result = related_symbols(graph, primary, "run")

    assert result[0]["evidence_path"] == "main.py"
    assert result[0]["evidence_line"] == 2


def test_no_primary():
    graph, _ = fixture()

    assert related_symbols(graph, [], "run") == []


def test_missing_graph():
    _, primary = fixture()

    assert related_symbols(None, primary, "run") == []


def test_unknown_symbol():
    graph, primary = fixture()
    primary[0]["symbol"] = "unknown"

    assert related_symbols(graph, primary, "unknown") == []


def test_failed_graph():
    graph, primary = fixture()
    graph["status"] = "failed"

    assert related_symbols(graph, primary, "run") == []


def test_duplicate_edges():
    graph, primary = fixture()
    graph["edges"] *= 4

    assert len(related_symbols(graph, primary, "run")) == 2


def test_invalid_target():
    graph, primary = fixture()
    graph["edges"][0]["target"] = "missing"

    result = related_symbols(graph, primary, "run")

    assert len(result) == 1
    assert result[0]["relationship"] == "caller"


def test_inheritance():
    graph, primary = fixture()
    graph["edges"][0]["relationship"] = "inherits"

    result = related_symbols(graph, primary, "run")

    assert result[0]["relationship"] == "base_class"


def test_related_context_without_keyword_match():
    graph, primary = fixture()
    relationships = related_symbols(graph, primary, "run")

    documents = [
        SearchDocument(
            "support",
            "helper.py",
            "verify",
            "function",
            10,
            11,
            "def verify():\n    return True",
        )
    ]

    result = select_symbol_context(documents, relationships, primary)

    assert len(result) == 1
    assert result[0]["symbol"] == "verify"
    assert result[0]["context_role"] == "supporting_symbol"
    assert result[0]["end_line"] == 11


def test_primary_not_duplicated():
    graph, primary = fixture()
    relationships = related_symbols(graph, primary, "run")

    documents = [
        SearchDocument(
            "primary",
            "helper.py",
            "verify",
            "function",
            10,
            11,
            "def verify(): pass",
        )
    ]

    assert select_symbol_context(documents, relationships, primary) == []


def test_excerpt_limit():
    graph, primary = fixture()
    relationships = related_symbols(graph, primary, "run")

    documents = [
        SearchDocument(
            "support",
            "helper.py",
            "verify",
            "function",
            10,
            100,
            "x" * 2000,
        )
    ]

    result = select_symbol_context(documents, relationships, primary)

    assert len(result[0]["excerpt"]) == 1200
    assert result[0]["end_line"] == 10


def test_exact_symbol_selection():
    graph, primary = fixture()
    relationships = related_symbols(graph, primary, "run")

    documents = [
        SearchDocument(
            "unrelated",
            "helper.py",
            "other",
            "function",
            10,
            11,
            "def other(): pass",
        )
    ]

    assert select_symbol_context(documents, relationships, primary) == []
