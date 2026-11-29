import json
from copy import deepcopy
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from backend.ai.providers.contracts import ProviderError
from backend.analysis import ai_review as engine
from backend.schemas.review import ReviewRequest
from backend.services import ai_review_service as service


@pytest.fixture
def sources():
    return {
        "main.py": "def divide(a, b):\n    return a / b\n",
        "other.py": "print(1)\n",
    }


@pytest.fixture
def result():
    return {
        "status": "completed",
        "findings": [],
        "summary": {"api_calls": 0, "finding_count": 0},
    }


def candidate(**updates):
    return {
        "window_id": "W1",
        "start_line": 2,
        "end_line": 2,
        "category": "correctness",
        "severity": "medium",
        "message": "Division can fail for a zero denominator.",
        "remediation": "Validate the denominator before division.",
        "evidence": "    return a / b",
        **updates,
    }


def response_text(*items):
    return json.dumps({"findings": list(items)})


def validate(text, sources, result, scope="repository"):
    windows = engine.build_windows(sources, result, scope)

    return engine.validate_response(text, windows, sources, result, scope)


def test_default_consent_disabled():
    assert ReviewRequest().allow_cloud is False


@pytest.mark.parametrize("value", ["true", 1, None])
def test_consent_requires_boolean(value):
    with pytest.raises(ValidationError):
        ReviewRequest(allow_cloud=value)


def test_exact_source_accepted(sources, result):
    findings, rejected = validate(response_text(candidate()), sources, result)

    assert rejected == 0
    assert len(findings) == 1
    assert findings[0]["origin"] == "ai"
    assert findings[0]["confidence"] == "medium"
    assert findings[0]["path"] == "main.py"
    assert len(findings[0]["source_fingerprint"]) == 64


@pytest.mark.parametrize(
    "updates",
    [
        {"window_id": "W99"},
        {"start_line": 99, "end_line": 99},
        {"start_line": 2, "end_line": 1},
        {"evidence": "invented source"},
        {"evidence": "return a / b"},
        {"window_id": "W2"},
    ],
)
def test_unsupported_evidence_rejected(sources, result, updates):
    findings, rejected = validate(response_text(candidate(**updates)), sources, result)

    assert findings == []
    assert rejected == 1


@pytest.mark.parametrize(
    "text",
    [
        "not JSON",
        "{}",
        '{"findings": "invalid"}',
        '{"findings": [], "unexpected": true}',
        response_text(candidate(severity="critical")),
        response_text(candidate(start_line=True)),
        response_text(candidate(category="unknown")),
        response_text(candidate(path="foreign.py")),
        response_text(*[candidate() for _ in range(11)]),
    ],
)
def test_malformed_response_rejected(sources, result, text):
    findings, rejected = validate(text, sources, result)

    assert findings is None
    assert rejected == 0


def test_empty_response_valid(sources, result):
    assert validate(response_text(), sources, result) == ([], 0)


def test_context_budget():
    sources = {f"file_{i:03}.py": "value = 1\n" * 200 for i in range(100)}

    windows = engine.build_windows(
        sources, {"findings": [], "summary": {}}, "repository"
    )

    assert windows
    assert len(windows) <= engine.MAX_WINDOWS
    assert len(engine.encode_prompt(windows).encode()) <= 9000


def test_unsupported_file_not_sent(result):
    windows = engine.build_windows(
        {"README.md": "documentation"},
        result,
        "repository",
    )

    assert windows == []


def test_diff_windows_only_changed_lines(sources, result):
    result["summary"]["diff_ranges"] = {"main.py": [[2, 2]]}

    windows = engine.build_windows(sources, result, "diff")

    assert len(windows) == 1
    assert windows[0]["start_line"] == 2
    assert windows[0]["end_line"] == 2

    findings, rejected = validate(response_text(candidate()), sources, result, "diff")

    assert len(findings) == 1
    assert rejected == 0


def test_unchanged_diff_no_context(sources, result):
    result["summary"]["diff_ranges"] = {}

    assert engine.build_windows(sources, result, "diff") == []


def test_duplicate_ai_findings(sources, result):
    findings, rejected = validate(
        response_text(candidate(), candidate()), sources, result
    )

    assert rejected == 0

    merged = engine.merge_findings(result, findings)

    assert len(merged["findings"]) == 1
    assert merged["summary"]["ai_duplicate_findings"] == 1
    assert merged["summary"]["finding_count"] == 1


def test_static_findings_preserved(sources, result):
    findings, _ = validate(response_text(candidate()), sources, result)

    static = deepcopy(findings[0])
    static["origin"] = "static"
    result["findings"] = [static]

    merged = engine.merge_findings(result, findings)

    assert merged["findings"] == [static]
    assert merged["summary"]["ai_finding_count"] == 0


@pytest.fixture
def mocked_ai(monkeypatch):
    calls = {"quota": 0, "generation": 0}

    def reserve(path):
        assert path.name == "lite_usage.sqlite3"
        calls["quota"] += 1
        return True, "reserved", 14

    def generate(request, **kwargs):
        assert kwargs == {
            "preferred": "groq",
            "allow_cloud": True,
        }

        assert len(request.prompt.encode()) <= 9000

        calls["generation"] += 1

        return SimpleNamespace(
            result=SimpleNamespace(
                provider="groq",
                model="mock-test-model",
                text=response_text(candidate()),
                duration_ms=10,
                input_tokens=100,
                output_tokens=50,
            )
        )

    monkeypatch.setattr(service.lite_service, "reserve_credit", reserve)

    monkeypatch.setattr(
        service.generation_router,
        "candidates",
        lambda *args, **kwargs: [object()],
    )

    monkeypatch.setattr(service.generation_router, "generate", generate)

    return calls


def test_no_consent_no_inference(sources, result, mocked_ai):
    original = deepcopy(result)

    output = service.enhance_review(ReviewRequest(), sources, result)

    assert output == original
    assert mocked_ai == {"quota": 0, "generation": 0}


def test_successful_ai_review(sources, result, mocked_ai):
    output = service.enhance_review(ReviewRequest(allow_cloud=True), sources, result)

    assert output["summary"]["ai_status"] == "completed"
    assert output["summary"]["api_calls"] == 1
    assert output["summary"]["ai_finding_count"] == 1
    assert mocked_ai == {"quota": 1, "generation": 1}


def test_quota_denial(sources, result, mocked_ai, monkeypatch):
    monkeypatch.setattr(
        service.lite_service,
        "reserve_credit",
        lambda path: (False, "daily_limit", 0),
    )

    output = service.enhance_review(ReviewRequest(allow_cloud=True), sources, result)

    assert output["summary"]["ai_status"] == "daily_limit"
    assert output["summary"]["api_calls"] == 0
    assert mocked_ai["generation"] == 0


def test_provider_failure(sources, result, mocked_ai, monkeypatch):
    def fail(*args, **kwargs):
        raise ProviderError("groq", "timeout", True)

    monkeypatch.setattr(service.generation_router, "generate", fail)

    output = service.enhance_review(ReviewRequest(allow_cloud=True), sources, result)

    assert output["summary"]["ai_status"] == "provider_error"
    assert output["summary"]["ai_credit_reserved"] is True
    assert output["summary"]["ai_error_code"] == "timeout"
    assert output["summary"]["ai_error_provider"] == "groq"
    assert output["summary"]["ai_error_retryable"] is True
    assert output["summary"]["ai_provider_attempts"] == []
    assert output["summary"]["api_calls"] == 0
    assert output["findings"] == []


def test_access_revalidation_before_quota(sources, result, mocked_ai):
    def deny():
        raise PermissionError("Access revoked")

    with pytest.raises(PermissionError):
        service.enhance_review(
            ReviewRequest(allow_cloud=True),
            sources,
            result,
            revalidate=deny,
        )

    assert mocked_ai == {"quota": 0, "generation": 0}


def test_busy_no_inference(sources, result, mocked_ai):
    assert service.lite_service.cloud_slots.acquire(blocking=False)

    try:
        output = service.enhance_review(
            ReviewRequest(allow_cloud=True), sources, result
        )

        assert output["summary"]["ai_status"] == "busy"
        assert mocked_ai == {"quota": 0, "generation": 0}

    finally:
        service.lite_service.cloud_slots.release()
