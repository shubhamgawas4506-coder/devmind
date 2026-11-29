import pytest

from backend.ai.retrieval.bm25 import SearchDocument, search
from backend.ai.retrieval.reasoning import classify_intent
from backend.ai.retrieval.symbol_policy import (
    explicit_identifier,
    filter_audit_findings,
    focus_sources,
    strict_relationship,
    symbol_match,
)


def document(identifier, symbol, content, kind="method"):
    return SearchDocument(identifier, "src/module.py", symbol, kind, 1, 5, content)


def test_qualified_symbol_not_other_class():
    assert symbol_match("Explain Signer.sign", "Signer.sign")
    assert not symbol_match("Explain Signer.sign", "TimestampSigner.sign")


def test_module_qualified_symbol():
    assert symbol_match("Explain package.module.Signer.sign", "Signer.sign")


def test_exact_definition_outranks_documentation():
    docs = [
        document("a", "", "Signer sign call " * 50, "text"),
        document("b", "Signer.sign", "def sign(self): pass"),
        document("c", "TimestampSigner.sign", "sign call " * 30),
    ]

    results = search("What functions does Signer.sign call?", docs)

    assert results[0]["chunk_id"] == "b"


def test_unknown_identifier_returns_no_sources():
    docs = [
        document("a", "Signer", "unknown symbol xyz"),
        document("b", "Other", "nonexistent symbol"),
    ]

    assert search("UnknownNonexistentSymbolXYZ", docs) == []


def test_known_identifier_retained():
    docs = [
        document("a", "Signer.get_signature", "def get_signature(): pass"),
        document("b", "Other.get_signature", "def get_signature(): pass"),
    ]

    results = search("Signer.get_signature", docs)

    assert results[0]["chunk_id"] == "a"


def test_exact_graph_seed():
    sources = [
        {"symbol": "TimestampSigner.sign"},
        {"symbol": "Signer.sign"},
        {"symbol": ""},
    ]

    assert focus_sources("Explain Signer.sign", sources) == [sources[1]]


def test_comparison_preserves_both_symbols():
    sources = [
        {"symbol": "Signer"},
        {"symbol": "TimestampSigner"},
        {"symbol": "Other"},
    ]

    assert focus_sources("Compare Signer and TimestampSigner", sources) == sources[:2]


@pytest.mark.parametrize(
    "question,relation,expected",
    [
        ("Who calls want_bytes?", "caller", True),
        ("Who calls want_bytes?", "callee", False),
        ("Which classes inherit BadSignature?", "subclass", True),
        ("Which classes inherit BadSignature?", "constructor_caller", False),
        ("What is the base class?", "base_class", True),
        ("What is the base class?", "subclass", False),
        ("What will be affected if I modify Signer.sign?", "caller", True),
        ("What will be affected if I modify Signer.sign?", "callee", False),
        ("What functions does Signer.sign call?", "callee", True),
        ("What functions does Signer.sign call?", "caller", False),
    ],
)
def test_relationship_direction(question, relation, expected):
    assert strict_relationship(question, relation) == expected


def test_inheritance_intent():
    assert classify_intent("Which classes inherit BadSignature?") == "execution_flow"


def test_security_audit_excludes_quality():
    findings = [
        {"category": "quality", "rule": "QLT001"},
        {"category": "security", "rule": "SEC001"},
    ]

    assert filter_audit_findings("Security audit", findings) == findings[1:]


def test_general_audit_preserves_findings():
    findings = [{"category": "quality"}]

    assert filter_audit_findings("code review", findings) == findings


@pytest.mark.parametrize(
    "question,expected",
    [
        ("UnknownNonexistentSymbolXYZ", "UnknownNonexistentSymbolXYZ"),
        ("Signer.sign", "Signer.sign"),
        ("want_bytes", "want_bytes"),
        ("Explain signing", None),
        ("security", None),
    ],
)
def test_explicit_identifier(question, expected):
    assert explicit_identifier(question) == expected
