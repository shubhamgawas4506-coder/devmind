import json

import pytest

from backend.ai.retrieval.reasoning import (
    classify_intent,
    reasoning_context,
)
from backend.services.lite_service import (
    MAX_CONTEXT_BYTES,
    LiteQuestion,
    build_prompt,
    enhance,
)


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("What will be affected if I modify this?", "impact_analysis"),
        ("Find security vulnerabilities", "security"),
        ("Why does this function fail with an error?", "debugging"),
        ("Compare these two functions", "comparison"),
        ("Who calls this method?", "execution_flow"),
        ("Explain the architecture", "architecture"),
        ("Suggest a refactor", "implementation_guidance"),
        ("How does authentication work?", "code_explanation"),
        ("Signer.get_signature", "repository_search"),
        ("  WHO   CALLS this method?  ", "execution_flow"),
    ],
)
def test_classification(question, expected):
    assert classify_intent(question) == expected


def test_missing_evidence():
    result = reasoning_context("Explain code", None)

    assert result["evidence_available"] is False
    assert result["primary_sources"] == 0
    assert result["symbol_sources"] == 0
    assert result["dependency_sources"] == 0
    assert len(result["limitations"]) == 4


def test_primary_evidence():
    result = reasoning_context(
        "Explain code",
        {"sources": [{"path": "main.py"}]},
    )

    assert result["primary_sources"] == 1
    assert result["evidence_available"] is True


def test_symbol_evidence():
    result = reasoning_context(
        "Who calls main?",
        {
            "sources": [
                {"path": "main.py"},
                {
                    "path": "caller.py",
                    "context_role": "symbol_context",
                },
            ]
        },
    )

    assert result["primary_sources"] == 1
    assert result["symbol_sources"] == 1
    assert result["dependency_sources"] == 0


def test_dependency_evidence():
    result = reasoning_context(
        "Explain architecture",
        {
            "sources": [
                {
                    "path": "service.py",
                    "context_role": "dependency_context",
                }
            ]
        },
    )

    assert result["primary_sources"] == 0
    assert result["dependency_sources"] == 1


def test_runtime_limitation():
    result = reasoning_context(
        "Who calls main?",
        {"sources": []},
    )

    assert any("runtime" in item for item in result["limitations"])


def test_prompt_includes_reasoning():
    payload = LiteQuestion(question="Who calls main?")

    result = json.loads(
        build_prompt(
            payload,
            {"answer": "", "sources": [{"path": "main.py"}]},
        )
    )

    assert result["reasoning"]["intent"] == "execution_flow"
    assert result["reasoning"]["primary_sources"] == 1


def test_general_prompt_has_no_repository_reasoning():
    result = json.loads(build_prompt(LiteQuestion(question="Hello")))

    assert "reasoning" not in result


def test_reasoning_respects_prompt_budget():
    payload = LiteQuestion(question="Explain architecture")

    evidence = {
        "answer": "a" * 2000,
        "sources": [{"path": "main.py", "excerpt": "x" * 4000} for _ in range(8)],
    }

    prompt = build_prompt(payload, evidence)
    result = json.loads(prompt)

    assert len(prompt.encode("utf-8")) <= MAX_CONTEXT_BYTES

    assert result["reasoning"]["primary_sources"] == len(
        result["repository_evidence"]["sources"]
    )


def test_no_consent_preserves_local_response():
    local = {
        "answer": "Local evidence",
        "sources": [],
        "mode": "local",
        "api_calls": 0,
    }

    result = enhance(
        LiteQuestion(question="Explain code", allow_cloud=False),
        local,
    )

    assert result == local


def test_changed_index_blocks_cloud(monkeypatch):
    def unexpected_request(*args, **kwargs):
        pytest.fail("Cloud request must not occur")

    monkeypatch.setattr(
        "backend.services.lite_service.reserve_credit",
        unexpected_request,
    )

    local = {
        "answer": "Index changed",
        "sources": [],
        "mode": "local",
        "api_calls": 0,
        "dependency_status": "index_changed",
    }

    result = enhance(
        LiteQuestion(question="Explain code", allow_cloud=True),
        local,
    )

    assert result == local
