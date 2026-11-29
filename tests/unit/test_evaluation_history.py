import json
from copy import deepcopy

from backend.ai.retrieval.evaluation_history import (
    compare_reports,
    compatible,
    find_baseline,
)


def report():
    return {
        "evaluation_version": "1.0.0",
        "run_id": "old",
        "metadata": {
            "dataset": "test-v1",
            "repository_id": "repo",
            "source_hash": "hash",
            "index_version": "1",
        },
        "summary": {
            "case_pass_rate": 1.0,
            "mean_recall_at_5": 1.0,
            "mean_reciprocal_rank": 1.0,
            "source_integrity_rate": 1.0,
            "average_latency_ms": 100,
            "p95_latency_ms": 150,
            "maximum_latency_ms": 150,
            "cloud_free": True,
        },
        "results": [
            {
                "name": "case",
                "question": "Explain login",
                "passed": True,
                "retrieval": "hybrid_rrf",
                "semantic_status": "ready",
            }
        ],
    }


def test_compatible_reports():
    old = report()
    assert compatible(old, deepcopy(old))


def test_changed_repository_rejected():
    old = report()
    new = deepcopy(old)
    new["metadata"]["repository_id"] = "other"

    assert not compatible(old, new)


def test_changed_source_rejected():
    old = report()
    new = deepcopy(old)
    new["metadata"]["source_hash"] = "different"

    assert not compatible(old, new)


def test_changed_dataset_rejected():
    old = report()
    new = deepcopy(old)
    new["metadata"]["dataset"] = "test-v2"

    assert not compatible(old, new)


def test_changed_question_rejected():
    old = report()
    new = deepcopy(old)
    new["results"][0]["question"] = "Explain logout"

    assert not compatible(old, new)


def test_quality_regression():
    old = report()
    new = deepcopy(old)
    new["summary"]["mean_recall_at_5"] = 0.5

    result = compare_reports(old, new)

    assert result["status"] == "regression"
    assert "mean_recall_at_5" in result["quality_regressions"]


def test_new_case_failure():
    old = report()
    new = deepcopy(old)
    new["results"][0]["passed"] = False

    result = compare_reports(old, new)

    assert result["newly_failed_cases"] == ["case"]


def test_latency_improvement():
    old = report()
    new = deepcopy(old)
    new["summary"]["average_latency_ms"] = 75

    result = compare_reports(old, new)

    assert result["latency_comparable"]
    assert result["latency"]["average_latency_ms"]["delta_ms"] == -25


def test_different_modes_not_compared():
    old = report()
    new = deepcopy(old)
    new["results"][0]["retrieval"] = "persistent_bm25"

    result = compare_reports(old, new)

    assert not result["latency_comparable"]
    assert result["latency"] == {}


def test_cloud_regression():
    old = report()
    new = deepcopy(old)
    new["summary"]["cloud_free"] = False

    assert compare_reports(old, new)["status"] == "regression"


def test_incompatible_comparison():
    old = report()
    new = deepcopy(old)
    new["metadata"]["index_version"] = "2"

    assert compare_reports(old, new)["status"] == "incompatible"


def test_find_baseline(tmp_path):
    old = report()
    new = deepcopy(old)
    new["run_id"] = "new"

    (tmp_path / "old.json").write_text(
        json.dumps(old),
        encoding="utf-8",
    )

    (tmp_path / "invalid.json").write_text(
        "invalid",
        encoding="utf-8",
    )

    assert find_baseline(tmp_path, new) == old


def test_ignore_current_report(tmp_path):
    current = report()

    (tmp_path / "current.json").write_text(
        json.dumps(current),
        encoding="utf-8",
    )

    assert find_baseline(tmp_path, current) is None
