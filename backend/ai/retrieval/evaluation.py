"""Local, deterministic evaluation of repository retrieval."""

import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from math import ceil
from pathlib import Path
from uuid import uuid4

from backend.ai.retrieval.citations import (
    SOURCE_GROUPS,
    source_fingerprint,
    verify_excerpt,
)
from backend.ai.retrieval.evaluation_history import (
    compare_reports,
    find_baseline,
)

EVALUATION_VERSION = "1.0.0"


@dataclass(frozen=True, slots=True)
class EvaluationCase:
    name: str
    question: str
    expected_symbols: tuple[str, ...] = ()
    expected_first: str | None = None
    expect_empty: bool = False
    expected_relationships: tuple[str, ...] = ()


def evaluate_case(case, result, files, latency_ms):
    primary = result.get("sources", [])
    symbols = [item.get("symbol", "") for item in primary]

    sources = [item for group in SOURCE_GROUPS for item in result.get(group, [])]

    registry = result.get("citations", [])
    ids = [item.get("id") for item in registry]
    registry_map = {item.get("id"): item for item in registry}

    expected = set(case.expected_symbols)
    matched = expected.intersection(symbols)

    recall = len(matched) / len(expected) if expected else None

    reciprocal_rank = None

    if expected:
        reciprocal_rank = next(
            (1 / rank for rank, symbol in enumerate(symbols, 1) if symbol in expected),
            0.0,
        )

    checks = {
        "zero_cloud_calls": result.get("api_calls") == 0,
        "primary_budget": len(primary) <= 5,
        "citation_budget": len(registry) <= 8,
        "unique_citations": len(ids) == len(set(ids)),
        "citation_count": len(registry) == len(sources),
        "zero_rejected_sources": result.get("citation_rejected") == 0,
    }

    if case.expect_empty:
        checks["empty_result"] = not sources
    elif expected:
        checks["expected_symbols"] = expected.issubset(symbols)

    if case.expected_first is not None:
        checks["first_symbol"] = bool(symbols) and symbols[0] == case.expected_first

    relationships = {
        item.get("relationship") for item in sources if item.get("relationship")
    }

    if case.expected_relationships:
        checks["expected_relationships"] = set(case.expected_relationships).issubset(
            relationships
        )

    verified = 0

    for item in sources:
        content = files.get(item.get("path"))
        citation = registry_map.get(item.get("citation_id"), {})

        valid = (
            isinstance(content, str)
            and verify_excerpt(item, content)
            and item.get("source_verified") is True
            and item.get("source_fingerprint") == source_fingerprint(content)
            and citation.get("source_verified") is True
            and citation.get("path") == item.get("path")
            and citation.get("start_line") == item.get("start_line")
            and citation.get("end_line") == item.get("end_line")
            and citation.get("source_fingerprint") == item.get("source_fingerprint")
        )

        verified += int(valid)

    checks["source_integrity"] = verified == len(sources)

    return {
        "name": case.name,
        "question": case.question,
        "passed": all(checks.values()),
        "checks": checks,
        "primary_symbols": symbols,
        "expected_symbols": list(case.expected_symbols),
        "recall_at_5": recall,
        "reciprocal_rank": reciprocal_rank,
        "source_count": len(sources),
        "verified_sources": verified,
        "latency_ms": round(latency_ms, 2),
        "retrieval": result.get("retrieval", "none"),
        "semantic_status": result.get("semantic_status", "not_applicable"),
        "semantic_reason": result.get("semantic_reason"),
        "semantic_skip_reason": result.get("semantic_skip_reason"),
        "semantic_diagnostics": result.get("semantic_diagnostics"),
    }


def percentile(values, fraction):
    if not values:
        return None

    ordered = sorted(values)
    index = max(0, ceil(len(ordered) * fraction) - 1)

    return ordered[index]


def summarize(results):
    count = len(results)
    passed = sum(item["passed"] for item in results)

    checks = [value for item in results for value in item["checks"].values()]

    recalls = [
        item["recall_at_5"] for item in results if item["recall_at_5"] is not None
    ]

    ranks = [
        item["reciprocal_rank"]
        for item in results
        if item["reciprocal_rank"] is not None
    ]

    latencies = [item["latency_ms"] for item in results]

    sources = sum(item["source_count"] for item in results)
    verified = sum(item["verified_sources"] for item in results)

    reasons = {}

    for item in results:
        reason = item["semantic_reason"]

        if reason:
            reasons[reason] = reasons.get(reason, 0) + 1

    return {
        "cases": count,
        "passed_cases": passed,
        "case_pass_rate": passed / count if count else None,
        "checks": len(checks),
        "passed_checks": sum(checks),
        "mean_recall_at_5": (sum(recalls) / len(recalls) if recalls else None),
        "mean_reciprocal_rank": (sum(ranks) / len(ranks) if ranks else None),
        "source_count": sources,
        "verified_sources": verified,
        "source_integrity_rate": verified / sources if sources else None,
        "average_latency_ms": (round(sum(latencies) / count, 2) if count else None),
        "p95_latency_ms": percentile(latencies, 0.95),
        "maximum_latency_ms": max(latencies) if latencies else None,
        "semantic_failures": reasons,
        "cloud_free": all(item["checks"]["zero_cloud_calls"] for item in results),
    }


def save_report(directory, metadata, results):
    """Write an atomic, uniquely named local report."""

    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)

    now = datetime.now(timezone.utc)
    run_id = uuid4().hex

    report = {
        "evaluation_version": EVALUATION_VERSION,
        "run_id": run_id,
        "created_at": now.isoformat(),
        "metadata": metadata,
        "summary": summarize(results),
        "results": results,
    }

    baseline = find_baseline(directory, report)

    report["comparison"] = (
        compare_reports(baseline, report)
        if baseline is not None
        else {"status": "no_compatible_baseline"}
    )

    destination = directory / (run_id + ".json")
    temporary = directory / (run_id + ".tmp")

    try:
        temporary.write_text(
            json.dumps(
                report,
                indent=2,
                ensure_ascii=True,
                allow_nan=False,
            ),
            encoding="utf-8",
        )

        os.replace(temporary, destination)

    finally:
        temporary.unlink(missing_ok=True)

    return destination, report
