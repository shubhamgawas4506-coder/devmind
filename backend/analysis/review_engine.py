"""Bounded static review normalization and source verification."""

import hashlib
import json
from collections import Counter
from difflib import SequenceMatcher

from backend.analysis.isolated_runner import run_isolated_analysis

REVIEW_ENGINE_VERSION = "1.0.0"

MAX_FINDINGS = 1000
MAX_FILES = 1500
MAX_SOURCE_BYTES = 8 * 1024 * 1024
MAX_DIFF_LINES = 5000
MAX_DIFF_BYTES = 512 * 1024

SEVERITY_ORDER = {
    "critical": 0,
    "high": 1,
    "medium": 2,
    "low": 3,
    "info": 4,
}

CONFIDENCE_LEVELS = {"high", "medium", "low"}


def digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def source_snapshot(sources):
    entries = [[path, digest(content)] for path, content in sorted(sources.items())]

    return digest(
        json.dumps(
            entries,
            ensure_ascii=True,
            separators=(",", ":"),
        )
    )


def select_sources(sources, paths=None):
    if paths is None:
        selected = dict(sources)
    else:
        if not paths or len(paths) > 100:
            raise ValueError("Invalid selected file count")

        if len(paths) != len(set(paths)):
            raise ValueError("Duplicate selected files")

        if any(path not in sources for path in paths):
            raise ValueError("Selected source file not found")

        selected = {path: sources[path] for path in paths}

    if len(selected) > MAX_FILES:
        raise ValueError("Review file limit exceeded")

    if (
        sum(len(content.encode("utf-8")) for content in selected.values())
        > MAX_SOURCE_BYTES
    ):
        raise ValueError("Review source limit exceeded")

    return selected


def changed_line_ranges(before, after):
    """Return added or replaced line ranges in the new source."""

    if any(len(source.encode("utf-8")) > MAX_DIFF_BYTES for source in (before, after)):
        raise ValueError("Diff source limit exceeded")

    old = before.splitlines()
    new = after.splitlines()

    if max(len(old), len(new)) > MAX_DIFF_LINES:
        raise ValueError("Diff line limit exceeded")

    matcher = SequenceMatcher(
        None,
        old,
        new,
        autojunk=True,
    )

    return [
        (start + 1, end)
        for tag, _, _, start, end in matcher.get_opcodes()
        if tag in {"insert", "replace"} and end > start
    ]


def normalize_finding(raw, sources):
    if not isinstance(raw, dict):
        return None

    path = raw.get("path")
    rule = raw.get("rule_id")
    severity = raw.get("severity")
    confidence = raw.get("confidence")
    category = raw.get("category")

    start = raw.get("line")
    end = raw.get("end_line", start)

    if not isinstance(path, str) or path not in sources:
        return None

    if not isinstance(rule, str) or not rule.strip() or len(rule) > 100:
        return None

    if (
        not isinstance(severity, str)
        or severity not in SEVERITY_ORDER
        or not isinstance(confidence, str)
        or confidence not in CONFIDENCE_LEVELS
        or category not in ("security", "quality")
    ):
        return None

    if type(start) is not int or type(end) is not int:
        return None

    lines = sources[path].splitlines()

    if not 1 <= start <= end <= len(lines):
        return None

    excerpt = "\n".join(lines[start - 1 : end])

    if not excerpt.strip():
        return None

    message = raw.get("message")
    remediation = raw.get("remediation")
    cwe = raw.get("cwe")

    if (
        not isinstance(message, str)
        or not message.strip()
        or not isinstance(remediation, str)
        or not remediation.strip()
    ):
        return None

    if cwe is not None:
        if not isinstance(cwe, str) or len(cwe) > 32:
            return None

    source_fingerprint = digest(excerpt)

    fingerprint = digest(
        json.dumps(
            [path, rule, start, end, source_fingerprint],
            ensure_ascii=True,
            separators=(",", ":"),
        )
    )

    return {
        "path": path,
        "rule_id": rule,
        "category": category,
        "severity": severity,
        "confidence": confidence,
        "origin": "static",
        "start_line": start,
        "end_line": end,
        "message": message[:2000],
        "remediation": remediation[:4000],
        "cwe": cwe,
        "fingerprint": fingerprint,
        "source_fingerprint": source_fingerprint,
    }


def normalize_review(result, sources):
    unique = {}
    rejected = 0
    duplicates = 0

    for raw in result.get("findings", []):
        finding = normalize_finding(raw, sources)

        if finding is None:
            rejected += 1
            continue

        key = finding["fingerprint"]

        if key in unique:
            duplicates += 1
            continue

        unique[key] = finding

    ordered = sorted(
        unique.values(),
        key=lambda item: (
            SEVERITY_ORDER[item["severity"]],
            item["path"],
            item["start_line"],
            item["rule_id"],
        ),
    )

    findings = ordered[:MAX_FINDINGS]

    truncated = len(ordered) > MAX_FINDINGS or result.get("summary", {}).get(
        "truncated", False
    )

    status = result["status"]

    if status == "completed" and (rejected or truncated):
        status = "partial"

    counts = Counter(item["severity"] for item in findings)

    return {
        "status": status,
        "engine_version": REVIEW_ENGINE_VERSION,
        "source_hash": source_snapshot(sources),
        "findings": findings,
        "summary": {
            "reviewed_files": len(sources),
            "analyzed_files": result.get("summary", {}).get("analyzed_files", 0),
            "unsupported_files": result.get("summary", {}).get("unsupported_files", 0),
            "failed_files": result.get("summary", {}).get("failed_files", 0),
            "finding_count": len(findings),
            "rejected_findings": rejected,
            "duplicate_findings": duplicates,
            "severity_counts": {key: counts[key] for key in SEVERITY_ORDER},
            "truncated": bool(truncated),
            "claim_verification": "static_candidate",
            "api_calls": 0,
        },
    }


def review_sources(sources, paths=None):
    selected = select_sources(sources, paths)

    result = run_isolated_analysis(selected)

    return normalize_review(result, selected)


def review_diff(sources, before_sources):
    """Review current source and retain findings intersecting changed lines."""

    if not sources or set(sources) != set(before_sources):
        raise ValueError("Diff sources do not match")

    if len(sources) > 20:
        raise ValueError("Diff file limit exceeded")

    selected = select_sources(sources)

    ranges = {
        path: changed_line_ranges(before_sources[path], content)
        for path, content in selected.items()
    }

    result = review_sources(selected)

    original_count = len(result["findings"])

    findings = [
        finding
        for finding in result["findings"]
        if any(
            finding["start_line"] <= end and finding["end_line"] >= start
            for start, end in ranges[finding["path"]]
        )
    ]

    counts = Counter(item["severity"] for item in findings)

    result["findings"] = findings

    result["summary"].update(
        {
            "finding_count": len(findings),
            "severity_counts": {key: counts[key] for key in SEVERITY_ORDER},
            "changed_files": sum(bool(items) for items in ranges.values()),
            "changed_lines": sum(
                end - start + 1 for items in ranges.values() for start, end in items
            ),
            "excluded_unchanged_findings": original_count - len(findings),
            "diff_ranges": {
                path: [list(item) for item in items] for path, items in ranges.items()
            },
            "baseline_hash": source_snapshot(before_sources),
            "baseline_origin": "client_supplied",
            "diff_strategy": "added_or_replaced_lines",
            "deletion_analysis": "not_performed",
        }
    )

    return result
