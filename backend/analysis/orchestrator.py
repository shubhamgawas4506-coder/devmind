"""Coordinate bounded static repository analysis."""

import json
from collections import Counter
from dataclasses import asdict
from pathlib import PurePosixPath

from backend.analysis.code_metrics import analyze_code_metrics
from backend.analysis.dependency_analyzer import analyze_dependencies
from backend.analysis.python_analyzer import analyze_python
from backend.analysis.security_analyzer import analyze_security
from backend.analysis.symbol_graph import analyze_symbols

ENGINE_VERSION = "1.0.0"
MAX_FILES = 1500
MAX_SOURCE_BYTES = 8 * 1024 * 1024
MAX_REPOSITORY_FINDINGS = 3000
MAX_RESULT_BYTES = 4 * 1024 * 1024
MAX_SYMBOLS_PER_FILE = 100


def json_size(value):
    return len(
        json.dumps(
            value,
            ensure_ascii=True,
            separators=(",", ":"),
        ).encode("utf-8")
    )


def infer_source_root(paths):
    if not paths:
        return ""

    parts = [PurePosixPath(path).parts for path in paths]
    wrapper = ""

    first = parts[0][0]

    if (
        all(len(part) > 1 and part[0] == first for part in parts)
        and not first.isidentifier()
    ):
        wrapper = first
        parts = [part[1:] for part in parts]

    if any(len(part) > 2 and part[0] == "src" for part in parts) or all(
        len(part) > 1 and part[0] == "src" for part in parts
    ):
        return f"{wrapper}/src" if wrapper else "src"

    return wrapper


def analyze_repository(sources: dict[str, str]) -> dict:
    if len(sources) > MAX_FILES:
        raise ValueError("Repository file limit exceeded")

    if (
        sum(len(source.encode("utf-8")) for source in sources.values())
        > MAX_SOURCE_BYTES
    ):
        raise ValueError("Repository source limit exceeded")

    python_sources = {
        path: source for path, source in sources.items() if path.lower().endswith(".py")
    }

    summary = {
        "total_files": len(sources),
        "python_files": len(python_sources),
        "unsupported_files": len(sources) - len(python_sources),
        "analyzed_files": 0,
        "failed_files": 0,
        "total_lines": sum(len(source.splitlines()) for source in sources.values()),
        "analyzed_lines": 0,
        "code_lines": 0,
        "comment_lines": 0,
        "blank_lines": 0,
        "functions": 0,
        "classes": 0,
        "async_functions": 0,
        "average_complexity": None,
        "maximum_complexity": None,
        "documentation_coverage": None,
        "security_findings": 0,
        "quality_findings": 0,
        "stored_findings": 0,
        "severity_counts": {
            "high": 0,
            "medium": 0,
            "low": 0,
        },
        "dependency_nodes": 0,
        "dependency_edges": 0,
        "circular_dependency_groups": 0,
        "external_packages": 0,
        "truncated": False,
    }

    file_results = []
    findings = []
    severity = Counter()
    complexity_sum = 0
    complexity_count = 0
    documented = 0
    max_complexity = None

    def add_finding(item):
        severity[item["severity"]] += 1

        if item["category"] == "security":
            summary["security_findings"] += 1
        else:
            summary["quality_findings"] += 1

        if len(findings) < MAX_REPOSITORY_FINDINGS:
            findings.append(item)
        else:
            summary["truncated"] = True

    for path, source in sorted(python_sources.items()):
        ast_result = analyze_python(source)

        if ast_result.status != "completed":
            summary["failed_files"] += 1

            file_results.append(
                {
                    "path": path,
                    "status": ast_result.status,
                    "syntax_error": ast_result.syntax_error,
                }
            )

            continue

        metrics = analyze_code_metrics(source)
        security = analyze_security(source)

        if metrics.status != "completed" or security.status != "completed":
            summary["failed_files"] += 1

            file_results.append(
                {
                    "path": path,
                    "status": "partial",
                    "metrics_status": metrics.status,
                    "security_status": security.status,
                }
            )

            continue

        summary["analyzed_files"] += 1
        summary["analyzed_lines"] += metrics.total_lines
        summary["code_lines"] += metrics.code_lines
        summary["comment_lines"] += metrics.comment_lines
        summary["blank_lines"] += metrics.blank_lines
        summary["functions"] += ast_result.functions
        summary["classes"] += ast_result.classes
        summary["async_functions"] += ast_result.async_functions

        for metric in metrics.function_metrics:
            complexity_sum += metric.complexity
            complexity_count += 1
            documented += int(metric.documented)

            if max_complexity is None:
                max_complexity = metric.complexity
            else:
                max_complexity = max(
                    max_complexity,
                    metric.complexity,
                )

        if security.truncated:
            summary["truncated"] = True

        for finding in security.findings:
            add_finding(
                {
                    "path": path,
                    **asdict(finding),
                }
            )

        for indicator in metrics.indicators:
            add_finding(
                {
                    "path": path,
                    "rule_id": indicator.code,
                    "category": "quality",
                    "severity": indicator.severity,
                    "confidence": "high",
                    "line": indicator.line,
                    "end_line": indicator.line,
                    "message": indicator.message,
                    "remediation": (
                        "Review and simplify the function where appropriate."
                    ),
                    "measured": indicator.measured,
                    "threshold": indicator.threshold,
                    "cwe": None,
                }
            )

        symbols_truncated = len(ast_result.symbols) > MAX_SYMBOLS_PER_FILE

        if symbols_truncated:
            summary["truncated"] = True

        file_results.append(
            {
                "path": path,
                "status": "completed",
                "lines": metrics.total_lines,
                "functions": metrics.functions,
                "classes": metrics.classes,
                "average_complexity": metrics.average_complexity,
                "maximum_complexity": metrics.maximum_complexity,
                "documentation_coverage": (metrics.documentation_coverage),
                "symbols": [
                    asdict(symbol)
                    for symbol in ast_result.symbols[:MAX_SYMBOLS_PER_FILE]
                ],
                "symbols_truncated": symbols_truncated,
            }
        )

    if complexity_count:
        summary["average_complexity"] = round(
            complexity_sum / complexity_count,
            2,
        )

        summary["documentation_coverage"] = round(
            100 * documented / complexity_count,
            2,
        )

    summary["maximum_complexity"] = max_complexity
    summary["severity_counts"].update(severity)
    summary["stored_findings"] = len(findings)

    source_root = infer_source_root(python_sources)

    architecture = None
    architecture_status = "not_applicable"

    if python_sources:
        try:
            graph = analyze_dependencies(
                python_sources,
                source_root=source_root,
                mixed_layout=True,
            )

            architecture = asdict(graph)
            architecture_status = "completed"

            summary["dependency_nodes"] = len(graph.nodes)
            summary["dependency_edges"] = len(graph.edges)

            summary["circular_dependency_groups"] = len(graph.cycles)

            summary["external_packages"] = len(graph.external_packages)

            if len(graph.nodes) != len(python_sources):
                architecture_status = "partial"

        except ValueError:
            architecture_status = "limit_or_layout_error"

    if architecture_status in {
        "partial",
        "limit_or_layout_error",
    }:
        summary["truncated"] = True

    symbol_graph = analyze_symbols(python_sources, source_root)

    summary["symbol_nodes"] = len(symbol_graph["symbols"])
    summary["symbol_edges"] = len(symbol_graph["edges"])

    if symbol_graph["status"] in {"partial", "limit"}:
        summary["truncated"] = True

    result = {
        "symbol_graph": symbol_graph,
        "engine_version": ENGINE_VERSION,
        "summary": summary,
        "files": file_results,
        "findings": findings,
        "architecture": architecture,
        "architecture_status": architecture_status,
        "source_root": source_root,
    }

    if json_size(result) > MAX_RESULT_BYTES:
        result["symbol_graph"] = {
            "status": "result_limit",
            "symbols": [],
            "edges": [],
            "truncated": True,
        }
        summary["truncated"] = True

    if json_size(result) > MAX_RESULT_BYTES:
        result["architecture"] = None
        result["architecture_status"] = "result_limit"
        summary["truncated"] = True

    if json_size(result) > MAX_RESULT_BYTES:
        for item in file_results:
            if item.get("symbols"):
                item["symbols"] = []
                item["symbols_truncated"] = True

        summary["truncated"] = True

    while findings and json_size(result) > MAX_RESULT_BYTES:
        del findings[max(0, len(findings) - 250) :]
        summary["stored_findings"] = len(findings)
        summary["truncated"] = True

    if json_size(result) > MAX_RESULT_BYTES:
        raise ValueError("Analysis result limit exceeded")

    if not python_sources:
        result["status"] = "unsupported"

    elif (
        summary["failed_files"] or summary["truncated"] or summary["unsupported_files"]
    ):
        result["status"] = "partial"

    else:
        result["status"] = "completed"

    return result
