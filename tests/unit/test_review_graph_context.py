"""Scope and evidence boundaries for graph-assisted reviews."""

import pytest

from backend.services.review_context_service import (
    verified_support,
)


@pytest.fixture
def sources():
    return {
        "main.py": "from helper import validate\nvalidate()\n",
        "helper.py": "def validate():\n    return True\n",
    }


@pytest.fixture
def symbol():
    return {
        "path": "helper.py",
        "start_line": 1,
        "end_line": 2,
        "excerpt": "def validate():\n    return True",
        "evidence_path": "main.py",
        "evidence_line": 2,
        "relationship": "callee",
    }


def test_valid_symbol_support(sources, symbol):
    assert verified_support(
        {"symbol_context": [symbol]},
        sources,
    ) == [symbol]


def test_foreign_symbol_rejected(sources, symbol):
    symbol["path"] = "foreign.py"

    assert (
        verified_support(
            {"symbol_context": [symbol]},
            sources,
        )
        == []
    )


def test_unselected_symbol_rejected(sources, symbol):
    assert (
        verified_support(
            {"symbol_context": [symbol]},
            {"main.py": sources["main.py"]},
        )
        == []
    )


def test_excluded_anchor_rejected(sources, symbol):
    assert (
        verified_support(
            {"symbol_context": [symbol]},
            {"helper.py": sources["helper.py"]},
        )
        == []
    )


def test_stale_symbol_excerpt_rejected(sources, symbol):
    symbol["excerpt"] = "def invented():"

    assert (
        verified_support(
            {"symbol_context": [symbol]},
            sources,
        )
        == []
    )


@pytest.mark.parametrize("line", [0, -1, 999, True, None])
def test_invalid_relationship_location(sources, symbol, line):
    symbol["evidence_line"] = line

    assert (
        verified_support(
            {"symbol_context": [symbol]},
            sources,
        )
        == []
    )


def test_valid_dependency_support(sources):
    item = {
        "path": "helper.py",
        "related_to": "main.py",
        "relationship": "imports",
        "import_line": 1,
        "start_line": 1,
        "end_line": 2,
        "excerpt": "def validate():\n    return True",
    }

    assert verified_support(
        {"dependency_context": [item]},
        sources,
    ) == [item]


def test_dependency_with_foreign_anchor(sources):
    item = {
        "path": "helper.py",
        "related_to": "foreign.py",
        "relationship": "imports",
        "import_line": 1,
        "start_line": 1,
        "end_line": 2,
        "excerpt": "def validate():\n    return True",
    }

    assert (
        verified_support(
            {"dependency_context": [item]},
            sources,
        )
        == []
    )
