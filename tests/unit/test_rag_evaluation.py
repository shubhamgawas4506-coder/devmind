import json

from backend.ai.retrieval.citations import attach_citations
from backend.ai.retrieval.evaluation import (
    EvaluationCase,
    evaluate_case,
    percentile,
    save_report,
    summarize,
)


def sample():
    files = {"auth.py": "def login():\n    return True"}

    result = attach_citations(
        {
            "api_calls": 0,
            "sources": [
                {
                    "path": "auth.py",
                    "symbol": "login",
                    "start_line": 1,
                    "end_line": 2,
                    "excerpt": files["auth.py"],
                }
            ],
        },
        files,
    )

    return result, files


def test_valid_evaluation():
    result, files = sample()

    evaluated = evaluate_case(
        EvaluationCase("login", "Explain login", ("login",), "login"),
        result,
        files,
        10,
    )

    assert evaluated["passed"]
    assert evaluated["recall_at_5"] == 1
    assert evaluated["reciprocal_rank"] == 1
    assert evaluated["verified_sources"] == 1


def test_missing_symbol_fails():
    result, files = sample()

    evaluated = evaluate_case(
        EvaluationCase("missing", "Explain logout", ("logout",)),
        result,
        files,
        10,
    )

    assert not evaluated["passed"]
    assert evaluated["recall_at_5"] == 0


def test_wrong_first_symbol_fails():
    result, files = sample()

    evaluated = evaluate_case(
        EvaluationCase("rank", "Explain login", ("login",), "logout"),
        result,
        files,
        10,
    )

    assert not evaluated["checks"]["first_symbol"]


def test_corrupt_excerpt_fails():
    result, files = sample()
    result["sources"][0]["excerpt"] = "fabricated source"

    evaluated = evaluate_case(
        EvaluationCase("corrupt", "Explain login"),
        result,
        files,
        10,
    )

    assert not evaluated["checks"]["source_integrity"]


def test_corrupt_fingerprint_fails():
    result, files = sample()
    result["sources"][0]["source_fingerprint"] = "0" * 64

    evaluated = evaluate_case(
        EvaluationCase("fingerprint", "Explain login"),
        result,
        files,
        10,
    )

    assert not evaluated["passed"]


def test_cloud_usage_fails():
    result, files = sample()
    result["api_calls"] = 1

    evaluated = evaluate_case(
        EvaluationCase("cloud", "Explain login"),
        result,
        files,
        10,
    )

    assert not evaluated["checks"]["zero_cloud_calls"]


def test_empty_result():
    result = attach_citations(
        {"api_calls": 0, "sources": []},
        {},
    )

    evaluated = evaluate_case(
        EvaluationCase("unknown", "UnknownXYZ", expect_empty=True),
        result,
        {},
        5,
    )

    assert evaluated["passed"]
    assert evaluated["recall_at_5"] is None


def test_unexpected_sources_fail():
    result, files = sample()

    evaluated = evaluate_case(
        EvaluationCase("unknown", "UnknownXYZ", expect_empty=True),
        result,
        files,
        5,
    )

    assert not evaluated["checks"]["empty_result"]


def test_relationship_requirement():
    result, files = sample()

    evaluated = evaluate_case(
        EvaluationCase(
            "relation",
            "Who calls login?",
            expected_relationships=("caller",),
        ),
        result,
        files,
        5,
    )

    assert not evaluated["checks"]["expected_relationships"]


def test_percentile():
    assert percentile([1, 2, 3, 4, 100], 0.95) == 100
    assert percentile([], 0.95) is None


def test_empty_summary():
    summary = summarize([])

    assert summary["cases"] == 0
    assert summary["case_pass_rate"] is None
    assert summary["source_integrity_rate"] is None


def test_summary_metrics():
    result, files = sample()

    evaluated = evaluate_case(
        EvaluationCase("login", "Explain login", ("login",)),
        result,
        files,
        25,
    )

    summary = summarize([evaluated])

    assert summary["case_pass_rate"] == 1
    assert summary["mean_recall_at_5"] == 1
    assert summary["source_integrity_rate"] == 1
    assert summary["p95_latency_ms"] == 25
    assert summary["cloud_free"]


def test_persistent_report(tmp_path):
    result, files = sample()

    evaluated = evaluate_case(
        EvaluationCase("login", "Explain login", ("login",)),
        result,
        files,
        10,
    )

    path, report = save_report(
        tmp_path,
        {"dataset": "test"},
        [evaluated],
    )

    assert json.loads(path.read_text()) == report
    assert report["summary"]["passed_cases"] == 1
    assert not list(tmp_path.glob("*.tmp"))


def test_reports_are_not_overwritten(tmp_path):
    first, _ = save_report(tmp_path, {}, [])
    second, _ = save_report(tmp_path, {}, [])

    assert first != second
    assert first.exists()
    assert second.exists()
