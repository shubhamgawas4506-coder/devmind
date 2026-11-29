import json

import pytest

from backend.ai.retrieval.citations import (
    attach_citations,
    prompt_citation_ids,
    retained_sources,
    source_fingerprint,
    valid_range,
    validate_generated_citations,
    verify_excerpt,
)
from backend.services.lite_service import (
    MAX_CONTEXT_BYTES,
    LiteQuestion,
    build_prompt,
    enhance,
)


def source(**changes):
    return {
        "path": "main.py",
        "start_line": 1,
        "end_line": 2,
        "excerpt": "def main():\n    return 1",
        "symbol": "main",
        **changes,
    }


CONTENT = "def main():\n    return 1\n"


@pytest.mark.parametrize(
    "start,end,count,expected",
    [
        (1, 2, 3, True),
        (1, 1, 1, True),
        (0, 2, 3, False),
        (-1, 2, 3, False),
        (3, 2, 3, False),
        (1, 4, 3, False),
        (True, 2, 3, False),
        ("1", 2, 3, False),
    ],
)
def test_line_ranges(start, end, count, expected):
    assert valid_range(start, end, count) == expected


def test_exact_excerpt():
    assert verify_excerpt(source(), CONTENT)


def test_missing_file():
    assert not verify_excerpt(source(), None)


def test_wrong_excerpt():
    assert not verify_excerpt(
        source(excerpt="invented code"),
        CONTENT,
    )


def test_wrong_start_line():
    assert not verify_excerpt(
        source(start_line=2),
        CONTENT,
    )


def test_truncated_excerpt():
    assert verify_excerpt(
        source(excerpt="def main():\n    ret"),
        CONTENT,
    )


def test_empty_excerpt():
    assert not verify_excerpt(source(excerpt=""), CONTENT)


def test_crlf_normalization():
    assert verify_excerpt(
        source(),
        CONTENT.replace("\n", "\r\n"),
    )


def test_source_fingerprint():
    assert len(source_fingerprint(CONTENT)) == 64
    assert source_fingerprint(CONTENT) != source_fingerprint("changed")


def test_attach_verified_citation():
    result = attach_citations(
        {"sources": [source()]},
        {"main.py": CONTENT},
    )

    assert result["citation_status"] == "verified"
    assert result["sources"][0]["citation_id"] == "S1"
    assert result["citations"][0]["id"] == "S1"
    assert result["citation_rejected"] == 0


def test_reject_unknown_path():
    result = attach_citations(
        {"sources": [source(path="missing.py")]},
        {"main.py": CONTENT},
    )

    assert result["sources"] == []
    assert result["citation_status"] == "rejected"


def test_partial_verification():
    result = attach_citations(
        {"sources": [source(), source(path="missing.py")]},
        {"main.py": CONTENT},
    )

    assert len(result["citations"]) == 1
    assert result["citation_status"] == "partial"


def test_unique_citation_ids():
    result = attach_citations(
        {"sources": [source(), source()]},
        {"main.py": CONTENT},
    )

    assert [item["id"] for item in result["citations"]] == ["S1", "S2"]


def test_relationship_location():
    result = attach_citations(
        {
            "sources": [source()],
            "symbol_context": [
                source(
                    evidence_path="caller.py",
                    evidence_line=1,
                    relationship="caller",
                )
            ],
        },
        {
            "main.py": CONTENT,
            "caller.py": "main()\n",
        },
    )

    assert len(result["citations"]) == 2
    assert result["citations"][1]["relationship_location_verified"]


def test_invalid_relationship_location():
    result = attach_citations(
        {
            "symbol_context": [
                source(
                    evidence_path="missing.py",
                    evidence_line=1,
                )
            ]
        },
        {"main.py": CONTENT},
    )

    assert result["symbol_context"] == []
    assert result["citation_rejected"] == 1


def test_no_input_mutation():
    original = {"sources": [source()]}

    attach_citations(original, {"main.py": CONTENT})

    assert "citation_id" not in original["sources"][0]


@pytest.mark.parametrize(
    "answer,allowed,expected",
    [
        ("Uses the function [S1].", ["S1"], "references_valid"),
        ("Uses [S2].", ["S1"], "unsupported_citations"),
        ("Uses [S1] and [S9].", ["S1"], "unsupported_citations"),
        ("No references.", ["S1"], "missing_citations"),
        ("General answer.", [], "no_citations"),
        ("Uses [s1].", ["S1"], "references_valid"),
        ("Uses [S01].", ["S1"], "unsupported_citations"),
    ],
)
def test_generated_citations(answer, allowed, expected):
    result = validate_generated_citations(answer, allowed)

    assert result["status"] == expected
    assert result["claim_verification"] == "not_performed"


def test_prompt_budget_citation_membership():
    evidence = {
        "answer": "",
        "sources": [
            source(
                citation_id=f"S{i}",
                excerpt="x" * 4000,
            )
            for i in range(1, 9)
        ],
    }

    prompt = build_prompt(
        LiteQuestion(question="Explain main"),
        evidence,
    )

    sent = json.loads(prompt)["repository_evidence"]
    allowed = prompt_citation_ids(sent)

    assert len(prompt.encode("utf-8")) <= MAX_CONTEXT_BYTES
    assert 0 < len(allowed) < 8
    assert len(evidence["sources"]) == 8

    assert (
        validate_generated_citations("Uses [S8].", allowed)["status"]
        == "unsupported_citations"
    )


def test_retained_sources():
    local = attach_citations(
        {"sources": [source(), source()]},
        {"main.py": CONTENT},
    )

    sent = {
        "sources": [
            {
                "citation_id": "S1",
                "excerpt": "def main():",
                "end_line": 1,
            }
        ]
    }

    result = retained_sources(local, sent)

    assert len(result["sources"]) == 1
    assert len(result["citations"]) == 1
    assert result["sources"][0]["end_line"] == 1
    assert result["citations"][0]["end_line"] == 1
    assert result["sources"][0]["excerpt"] == "def main():"


def test_verification_failure_blocks_cloud(monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("Cloud request must not occur")

    monkeypatch.setattr(
        "backend.services.lite_service.reserve_credit",
        unexpected,
    )

    result = enhance(
        LiteQuestion(
            question="Explain main",
            allow_cloud=True,
        ),
        {
            "answer": "Unverified source",
            "sources": [],
            "citation_rejected": 1,
            "mode": "local",
            "api_calls": 0,
        },
    )

    assert result["api_calls"] == 0
    assert "verification failed" in result["notice"]


def test_missing_citations_blocks_cloud(monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("Cloud request must not occur")

    monkeypatch.setattr(
        "backend.services.lite_service.reserve_credit",
        unexpected,
    )

    result = enhance(
        LiteQuestion(
            question="Explain main",
            allow_cloud=True,
        ),
        {
            "answer": "No evidence",
            "sources": [],
            "mode": "local",
            "api_calls": 0,
        },
    )

    assert result["api_calls"] == 0
    assert "No verified source" in result["notice"]


def test_verified_prompt_removes_unsupported_findings():
    evidence = {
        "answer": "",
        "sources": [],
        "findings": [
            {
                "path": "main.py",
                "line": 5,
                "message": "Static finding",
            }
        ],
    }

    prompt = build_prompt(
        LiteQuestion(question="Explain security risks"),
        evidence,
        verified_only=True,
    )

    result = json.loads(prompt)

    assert result["repository_evidence"]["findings"] == []
    assert len(evidence["findings"]) == 1


def test_verified_prompt_preserves_supported_findings():
    evidence = {
        "answer": "",
        "sources": [source(citation_id="S1")],
        "findings": [
            {
                "path": "main.py",
                "line": 2,
                "message": "Supported static finding",
            },
            {
                "path": "missing.py",
                "line": 5,
                "message": "Unsupported static finding",
            },
        ],
    }

    prompt = build_prompt(
        LiteQuestion(question="Explain security risks"),
        evidence,
        verified_only=True,
    )

    result = json.loads(prompt)
    findings = result["repository_evidence"]["findings"]

    assert len(findings) == 1
    assert findings[0]["path"] == "main.py"
    assert findings[0]["line"] == 2


def test_verified_prompt_removes_findings_after_budget_trim():
    evidence = {
        "answer": "",
        "sources": [
            source(
                path=f"file{i}.py",
                citation_id=f"S{i}",
                excerpt="x" * 4000,
            )
            for i in range(1, 9)
        ],
        "findings": [
            {
                "path": "file8.py",
                "line": 1,
                "message": "Static finding",
            }
        ],
    }

    prompt = build_prompt(
        LiteQuestion(question="Explain security risks"),
        evidence,
        verified_only=True,
    )

    sent = json.loads(prompt)["repository_evidence"]

    assert len(prompt.encode("utf-8")) <= MAX_CONTEXT_BYTES
    assert "S8" not in prompt_citation_ids(sent)
    assert sent["findings"] == []
