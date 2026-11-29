import pytest
from pydantic import ValidationError

from backend.analysis.review_engine import (
    changed_line_ranges,
    normalize_finding,
    normalize_review,
    review_sources,
    select_sources,
    source_snapshot,
)
from backend.schemas.review import ReviewRequest

SOURCES = {
    "main.py": "import os\nos.system(command)\n",
    "helper.py": "def helper():\n    return 1\n",
}


def finding(**updates):
    return {
        "path": "main.py",
        "rule_id": "TEST001",
        "category": "security",
        "severity": "high",
        "confidence": "medium",
        "line": 2,
        "end_line": 2,
        "message": "Potential unsafe command execution.",
        "remediation": "Avoid shell execution.",
        "cwe": "CWE-78",
        **updates,
    }


def test_repository_scope():
    assert ReviewRequest().scope == "repository"


def test_selected_scope():
    request = ReviewRequest(
        scope="files",
        paths=["main.py"],
    )

    assert request.paths == ["main.py"]


@pytest.mark.parametrize(
    "path",
    [
        "../secret.py",
        "/etc/passwd",
        "C:/secret.py",
        "folder//main.py",
        "./main.py",
        "",
    ],
)
def test_unsafe_paths(path):
    with pytest.raises(ValidationError):
        ReviewRequest(scope="files", paths=[path])


def test_duplicate_paths():
    with pytest.raises(ValidationError):
        ReviewRequest(
            scope="files",
            paths=["main.py", "main.py"],
        )


def test_empty_file_scope():
    with pytest.raises(ValidationError):
        ReviewRequest(scope="files")


def test_repository_scope_rejects_paths():
    with pytest.raises(ValidationError):
        ReviewRequest(paths=["main.py"])


def test_selected_source_isolation():
    assert select_sources(SOURCES, ["main.py"]) == {"main.py": SOURCES["main.py"]}


def test_unknown_selected_file():
    with pytest.raises(ValueError):
        select_sources(SOURCES, ["foreign.py"])


def test_snapshot_order_independent():
    assert source_snapshot(SOURCES) == source_snapshot(
        dict(reversed(list(SOURCES.items())))
    )


def test_snapshot_changes_with_source():
    assert source_snapshot(SOURCES) != source_snapshot({**SOURCES, "main.py": "pass"})


def test_added_lines():
    assert changed_line_ranges("a\nb", "a\nx\nb") == [(2, 2)]


def test_replaced_lines():
    assert changed_line_ranges("a\nb", "a\nc") == [(2, 2)]


def test_deleted_lines():
    assert changed_line_ranges("a\nb", "a") == []


def test_unchanged_lines():
    assert changed_line_ranges("a", "a") == []


def test_diff_limit():
    with pytest.raises(ValueError):
        changed_line_ranges("", "x\n" * 5001)


def test_valid_finding():
    result = normalize_finding(finding(), SOURCES)

    assert result["origin"] == "static"
    assert result["start_line"] == 2
    assert len(result["fingerprint"]) == 64
    assert len(result["source_fingerprint"]) == 64


@pytest.mark.parametrize(
    "updates",
    [
        {"path": "foreign.py"},
        {"line": 0},
        {"end_line": 999},
        {"line": True},
        {"severity": "unknown"},
        {"confidence": "certain"},
        {"rule_id": ""},
        {"message": ""},
        {"remediation": ""},
    ],
)
def test_invalid_finding(updates):
    assert normalize_finding(finding(**updates), SOURCES) is None


def test_fingerprint_deterministic():
    assert normalize_finding(finding(), SOURCES) == normalize_finding(
        finding(), SOURCES
    )


def test_duplicate_finding_removed():
    result = normalize_review(
        {
            "status": "completed",
            "summary": {},
            "findings": [finding(), finding()],
        },
        SOURCES,
    )

    assert len(result["findings"]) == 1
    assert result["summary"]["duplicate_findings"] == 1


def test_invalid_evidence_marks_partial():
    result = normalize_review(
        {
            "status": "completed",
            "summary": {},
            "findings": [finding(path="foreign.py")],
        },
        SOURCES,
    )

    assert result["status"] == "partial"
    assert result["summary"]["rejected_findings"] == 1
    assert result["findings"] == []


def test_real_static_review():
    result = review_sources(SOURCES)

    assert result["status"] in {"completed", "partial"}
    assert result["summary"]["api_calls"] == 0
    assert result["summary"]["analyzed_files"] == 2
    assert any(item["category"] == "security" for item in result["findings"])


def test_unsupported_review():
    result = review_sources({"README.md": "# Example"})

    assert result["status"] == "unsupported"
    assert result["findings"] == []
