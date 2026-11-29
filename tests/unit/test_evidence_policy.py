import json

import pytest

from backend.ai.retrieval.dependency_context import related_paths
from backend.ai.retrieval.evidence_policy import (
    evidence_multiplier,
    evidence_policy,
    is_audit_question,
    relevant_findings,
)
from backend.services.lite_service import LiteQuestion, build_prompt


@pytest.mark.parametrize(
    "question",
    [
        "What will be affected if I modify validate_token?",
        "Who calls validate_token?",
        "Which classes inherit Signer?",
        "What depends on this function?",
    ],
)
def test_incoming_direction(question):
    assert evidence_policy(question)["incoming_first"]


def test_outgoing_direction():
    assert not evidence_policy("What functions does sign call?")["incoming_first"]


def test_architecture_budget():
    policy = evidence_policy("Explain the architecture")

    assert policy["prefer_dependencies"]
    assert policy["symbol_budget"] == 1


def test_execution_budget():
    assert evidence_policy("Trace execution")["symbol_budget"] == 3


def test_architecture_multiplier():
    assert (
        evidence_multiplier(
            "Explain architecture",
            {"kind": "class", "path": "service.py"},
        )
        > 1
    )


def test_execution_multiplier():
    assert (
        evidence_multiplier(
            "Trace execution",
            {"kind": "method", "path": "service.py"},
        )
        > 1
    )


def test_general_multiplier():
    assert (
        evidence_multiplier(
            "validate_token",
            {"kind": "method", "path": "service.py"},
        )
        == 1
    )


@pytest.mark.parametrize(
    "question",
    ["Find bugs", "Security audit", "Show findings"],
)
def test_explicit_audit(question):
    assert is_audit_question(question)


@pytest.mark.parametrize(
    "question",
    [
        "Explain BadSignature error",
        "How does security validation work?",
        "Improve validate_token",
        "What causes this bug?",
    ],
)
def test_targeted_question(question):
    assert not is_audit_question(question)


def test_impact_dependency_direction():
    graph = {
        "edges": [
            {"source": "main.py", "target": "helper.py", "line": 1},
            {"source": "caller.py", "target": "main.py", "line": 2},
        ]
    }

    result = related_paths(
        graph,
        [{"path": "main.py"}],
        "What is the impact if I modify main?",
    )

    assert result[0]["path"] == "caller.py"
    assert result[0]["relationship"] == "imported_by"


def finding(path="auth.py", line=5, category="security"):
    return {
        "path": path,
        "line": line,
        "category": category,
        "severity": "high",
        "rule": "SEC001" if category == "security" else "QLT001",
        "message": "Potential unsafe evaluation",
        "remediation": "Review input validation",
    }


def sources():
    return [
        {
            "path": "auth.py",
            "start_line": 1,
            "end_line": 10,
        }
    ]


def test_relevant_security_finding():
    result = relevant_findings(
        "Explain security risks in auth",
        [finding()],
        sources(),
    )

    assert len(result) == 1
    assert result[0]["line"] == 5


def test_unrelated_file_excluded():
    assert (
        relevant_findings(
            "Explain security risks",
            [finding("unrelated.py")],
            sources(),
        )
        == []
    )


def test_unrelated_line_excluded():
    assert (
        relevant_findings(
            "Explain security risks",
            [finding(line=100)],
            sources(),
        )
        == []
    )


def test_quality_not_security():
    assert (
        relevant_findings(
            "Explain security risks",
            [finding(category="quality")],
            sources(),
        )
        == []
    )


def test_findings_require_sources():
    assert (
        relevant_findings(
            "Explain security risks",
            [finding()],
            [],
        )
        == []
    )


def test_findings_deduplicated():
    assert (
        len(
            relevant_findings(
                "Explain security risks",
                [finding(), finding()],
                sources(),
            )
        )
        == 1
    )


def test_findings_budget():
    assert (
        len(
            relevant_findings(
                "Explain security risks",
                [finding(line=line) for line in range(1, 9)],
                sources(),
            )
        )
        == 3
    )


def test_findings_not_added_to_general_search():
    assert (
        relevant_findings(
            "validate_token",
            [finding()],
            sources(),
        )
        == []
    )


def test_prompt_does_not_mutate_evidence():
    evidence = {
        "answer": "Local answer",
        "sources": [{"path": "main.py", "excerpt": "x" * 4000} for _ in range(5)],
    }

    build_prompt(
        LiteQuestion(question="Explain main"),
        evidence,
    )

    assert len(evidence["sources"]) == 5


def test_prompt_preserves_small_findings():
    evidence = {
        "answer": "Local answer",
        "sources": [],
        "findings": [finding()],
    }

    result = json.loads(
        build_prompt(
            LiteQuestion(question="Explain security risks"),
            evidence,
        )
    )

    assert result["repository_evidence"]["findings"][0]["line"] == 5
