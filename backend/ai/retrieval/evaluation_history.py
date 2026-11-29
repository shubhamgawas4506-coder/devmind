"""Compare compatible local retrieval evaluation reports."""

import json
from pathlib import Path

MAX_REPORT_BYTES = 2 * 1024 * 1024
MAX_REPORTS = 100

IDENTITY_FIELDS = (
    "dataset",
    "repository_id",
    "source_hash",
    "index_version",
)

QUALITY_METRICS = (
    "case_pass_rate",
    "mean_recall_at_5",
    "mean_reciprocal_rank",
    "source_integrity_rate",
)

LATENCY_METRICS = (
    "average_latency_ms",
    "p95_latency_ms",
    "maximum_latency_ms",
)


def compatible(previous, current):
    if previous.get("evaluation_version") != current.get("evaluation_version"):
        return False

    old = previous.get("metadata", {})
    new = current.get("metadata", {})

    if not all(
        old.get(field) is not None and old.get(field) == new.get(field)
        for field in IDENTITY_FIELDS
    ):
        return False

    old_cases = [
        (item.get("name"), item.get("question")) for item in previous.get("results", [])
    ]

    new_cases = [
        (item.get("name"), item.get("question")) for item in current.get("results", [])
    ]

    return bool(old_cases) and old_cases == new_cases


def retrieval_profile(report):
    return [
        (
            item.get("retrieval"),
            item.get("semantic_status"),
        )
        for item in report.get("results", [])
    ]


def compare_reports(previous, current):
    if not compatible(previous, current):
        return {"status": "incompatible"}

    old = previous["summary"]
    new = current["summary"]

    quality = {}
    latency = {}
    regressions = []

    for name in QUALITY_METRICS:
        before = old.get(name)
        after = new.get(name)

        if before is None or after is None:
            continue

        delta = round(after - before, 8)

        quality[name] = {
            "previous": before,
            "current": after,
            "delta": delta,
        }

        if delta < 0:
            regressions.append(name)

    same_profile = retrieval_profile(previous) == retrieval_profile(current)

    if same_profile:
        for name in LATENCY_METRICS:
            before = old.get(name)
            after = new.get(name)

            if before is None or after is None:
                continue

            latency[name] = {
                "previous": before,
                "current": after,
                "delta_ms": round(after - before, 2),
                "change_percent": (
                    round((after - before) / before * 100, 2) if before > 0 else None
                ),
            }

    old_cases = {item["name"]: item for item in previous["results"]}

    failed_cases = [
        item["name"]
        for item in current["results"]
        if old_cases[item["name"]]["passed"] and not item["passed"]
    ]

    if old.get("cloud_free") and not new.get("cloud_free"):
        regressions.append("cloud_free")

    return {
        "status": "regression" if regressions or failed_cases else "stable",
        "baseline_run_id": previous.get("run_id"),
        "quality": quality,
        "quality_regressions": regressions,
        "newly_failed_cases": failed_cases,
        "latency_comparable": same_profile,
        "latency": latency,
        "latency_note": (
            "Observed timings; hardware load may differ."
            if same_profile
            else "Retrieval modes differ; timing comparison omitted."
        ),
    }


def find_baseline(directory, current):
    directory = Path(directory)

    candidates = sorted(
        directory.glob("*.json"),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )[:MAX_REPORTS]

    for path in candidates:
        try:
            if path.stat().st_size > MAX_REPORT_BYTES:
                continue

            previous = json.loads(path.read_text(encoding="utf-8"))

            if not isinstance(previous, dict):
                continue

            if previous.get("run_id") == current.get("run_id"):
                continue

            if compatible(previous, current):
                return previous

        except (OSError, ValueError, TypeError, AttributeError):
            continue

    return None
