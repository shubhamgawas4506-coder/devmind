"""Bounded intent-aware repository evidence policies."""

import re

from backend.ai.retrieval.lite import tokens
from backend.ai.retrieval.reasoning import classify_intent

FUNCTION_KINDS = {"function", "method", "async_function", "async_method"}

AUDIT_QUESTIONS = {
    "security",
    "bugs",
    "errors",
    "issues",
    "quality",
    "find bugs",
    "find errors",
    "find security vulnerabilities",
    "show security issues",
    "show findings",
    "list findings",
    "repository security audit",
    "security audit",
    "code quality",
    "code review",
    "find vulnerabilities",
    "what are the security issues",
    "what are the bugs",
    "what mistakes are there",
    "how can i improve this repository",
}


def evidence_policy(question):
    intent = classify_intent(question)
    lower = question.lower()

    incoming = intent == "impact_analysis" or bool(
        re.search(
            r"\b(caller|callers|called by|who calls|"
            r"used by|where is|uses|subclasses|"
            r"which classes inherit|what depends on)\b",
            lower,
        )
    )

    return {
        "intent": intent,
        "incoming_first": incoming,
        "symbol_budget": 1 if intent == "architecture" else 3,
        "dependency_budget": 3,
        "prefer_dependencies": intent == "architecture",
    }


def evidence_multiplier(question, item):
    intent = classify_intent(question)
    kind = item.get("kind", "")
    path = item.get("path", "").lower()

    if intent == "architecture":
        if kind in {"class", "module"}:
            return 1.18

        if path.endswith(("readme.md", "architecture.md")):
            return 1.12

    if intent in {"execution_flow", "impact_analysis"}:
        if kind in FUNCTION_KINDS:
            return 1.12

    return 1.0


def is_audit_question(question):
    normalized = " ".join(question.lower().strip(" ?.!").split())

    return normalized in AUDIT_QUESTIONS


def relevant_findings(question, findings, sources, limit=3):
    if not isinstance(findings, list):
        return []

    intent = classify_intent(question)

    if intent not in {"security", "debugging", "implementation_guidance"}:
        return []

    paths = {item["path"] for item in sources if isinstance(item.get("path"), str)}

    if not paths:
        return []

    query = set(tokens(question)) - {
        "security",
        "error",
        "errors",
        "bug",
        "bugs",
        "issue",
        "issues",
        "improve",
        "code",
        "vulnerability",
        "vulnerabilities",
        "explain",
        "function",
        "method",
        "find",
        "show",
    }

    severity = {
        "critical": 0,
        "high": 1,
        "medium": 2,
        "low": 3,
    }

    ranked = []

    for finding in findings[:3000]:
        if not isinstance(finding, dict):
            continue

        path = finding.get("path", finding.get("file"))
        line = finding.get("line")

        if path not in paths:
            continue

        if not isinstance(line, int) or line < 1:
            continue

        category = str(finding.get("category", "")).lower()
        rule = str(finding.get("rule", ""))

        if intent == "security" and not (
            category == "security" or rule.startswith("SEC")
        ):
            continue

        text = " ".join(
            str(finding.get(key, "")) for key in ("message", "remediation", "rule")
        )

        lexical_matches = len(query & set(tokens(text)))

        overlapping = any(
            source["path"] == path
            and source["start_line"] <= line <= source["end_line"]
            for source in sources
        )

        if not overlapping and not lexical_matches:
            continue

        item = {
            "path": path,
            "line": line,
            "rule": rule[:80],
            "severity": str(finding.get("severity", "unknown"))[:20],
            "category": category[:40],
            "message": str(finding.get("message", ""))[:400],
            "remediation": str(finding.get("remediation", ""))[:400],
            "confidence": str(finding.get("confidence", "unknown"))[:40],
        }

        ranked.append(
            (
                not overlapping,
                -lexical_matches,
                severity.get(item["severity"], 4),
                path,
                line,
                item,
            )
        )

    ranked.sort(key=lambda item: item[:5])

    selected = []
    seen = set()

    for entry in ranked:
        item = entry[-1]
        key = (item["path"], item["line"], item["rule"])

        if key in seen:
            continue

        seen.add(key)
        selected.append(item)

        if len(selected) >= max(1, min(limit, 3)):
            break

    return selected
