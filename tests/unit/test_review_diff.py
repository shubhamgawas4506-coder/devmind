import pytest
from pydantic import ValidationError

from backend.analysis import review_engine as engine
from backend.schemas.review import ReviewRequest


def request(**updates):
    return {
        "scope": "diff",
        "paths": ["main.py"],
        "before_sources": {"main.py": "pass"},
        "expected_source_hash": "a" * 64,
        **updates,
    }


def test_valid_diff_request():
    payload = ReviewRequest(**request())
    assert payload.scope == "diff"


@pytest.mark.parametrize(
    "updates",
    [
        {"paths": []},
        {"before_sources": {}},
        {"before_sources": {"foreign.py": "pass"}},
        {"expected_source_hash": None},
        {"expected_source_hash": "invalid"},
        {"scope": "files"},
        {"scope": "repository"},
        {"before_sources": {"main.py": "x" * 524289}},
        {"before_sources": {"main.py": "x\n" * 5001}},
    ],
)
def test_invalid_diff_request(updates):
    with pytest.raises(ValidationError):
        ReviewRequest(**request(**updates))


def fake_result(sources):
    findings = []

    for line in (1, 2, 3):
        findings.append(
            {
                "path": "main.py",
                "start_line": line,
                "end_line": line,
                "severity": "high",
            }
        )

    return {
        "status": "completed",
        "source_hash": engine.source_snapshot(sources),
        "findings": findings,
        "summary": {"finding_count": 3},
    }


def test_only_changed_lines_retained(monkeypatch):
    monkeypatch.setattr(engine, "review_sources", fake_result)

    result = engine.review_diff(
        {"main.py": "a\nchanged\nc"},
        {"main.py": "a\nb\nc"},
    )

    assert len(result["findings"]) == 1
    assert result["findings"][0]["start_line"] == 2
    assert result["summary"]["severity_counts"]["high"] == 1
    assert result["summary"]["changed_lines"] == 1
    assert result["summary"]["excluded_unchanged_findings"] == 2
    assert result["summary"]["baseline_origin"] == "client_supplied"


def test_unchanged_source_has_no_diff_findings(monkeypatch):
    monkeypatch.setattr(engine, "review_sources", fake_result)

    sources = {"main.py": "a\nb\nc"}

    result = engine.review_diff(sources, sources)

    assert result["findings"] == []
    assert result["summary"]["changed_lines"] == 0


def test_foreign_baseline_rejected():
    with pytest.raises(ValueError):
        engine.review_diff(
            {"main.py": "pass"},
            {"foreign.py": "pass"},
        )


def test_diff_hash_tracks_current_source(monkeypatch):
    monkeypatch.setattr(engine, "review_sources", fake_result)

    current = {"main.py": "a\nb\nc"}
    before = {"main.py": "a\nx\nc"}

    result = engine.review_diff(current, before)

    assert result["source_hash"] == engine.source_snapshot(current)
    assert result["summary"]["baseline_hash"] == engine.source_snapshot(before)
