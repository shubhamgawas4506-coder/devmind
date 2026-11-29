"""Deterministic hybrid retrieval with weighted rank fusion."""

import re
from math import isfinite

from backend.ai.retrieval.evidence_policy import evidence_multiplier
from backend.ai.retrieval.symbol_policy import (
    balanced_comparison_order,
    exact_occurrence,
    explicit_identifier,
    symbol_match,
)

RRF_K = 60
LEXICAL_WEIGHT = 0.55
SEMANTIC_WEIGHT = 0.45
MIN_SEMANTIC_SCORE = 0.30
MAX_RESULTS = 5
MAX_CANDIDATES = 20


def is_test(path):
    parts = path.lower().replace("\\", "/").split("/")
    filename = parts[-1]

    return (
        any(part in {"test", "tests", "__tests__"} for part in parts)
        or filename.startswith("test_")
        or filename.endswith("_test.py")
        or ".test." in filename
        or ".spec." in filename
    )


def wants_tests(question):
    return bool(
        re.search(
            r"\b(test|tests|testing|pytest|unittest|coverage)\b",
            question.lower(),
        )
    )


def exact_symbol(question, symbol):
    if not symbol:
        return False

    return symbol_match(question, symbol)


def overlap(first, second):
    if first["path"] != second["path"]:
        return False

    intersection = max(
        0,
        min(first["end_line"], second["end_line"])
        - max(first["start_line"], second["start_line"])
        + 1,
    )

    shorter = min(
        first["end_line"] - first["start_line"] + 1,
        second["end_line"] - second["start_line"] + 1,
    )

    return shorter > 0 and intersection / shorter >= 0.65


def eligible(item, semantic=False):
    score = item.get("score", 0)

    return (
        isinstance(score, (int, float))
        and isfinite(score)
        and score > 0
        and (not semantic or score >= MIN_SEMANTIC_SCORE)
        and bool(item.get("chunk_id"))
    )


def fuse(question, lexical, semantic, limit=MAX_RESULTS):
    limit = max(1, min(limit, MAX_RESULTS))

    candidates = {}
    target = explicit_identifier(question)

    for name, items, weight in (
        ("lexical", lexical, LEXICAL_WEIGHT),
        ("semantic", semantic, SEMANTIC_WEIGHT),
    ):
        seen = set()

        for rank, item in enumerate(items[:MAX_CANDIDATES], start=1):
            if not eligible(item, semantic=name == "semantic"):
                continue

            if target and not (
                symbol_match(target, item.get("symbol", ""))
                or exact_occurrence(target, item.get("excerpt", ""))
                or exact_occurrence(target, item.get("path", ""))
            ):
                continue

            chunk_id = item["chunk_id"]

            if chunk_id in seen:
                continue

            seen.add(chunk_id)

            if chunk_id not in candidates:
                candidates[chunk_id] = {
                    **item,
                    "fusion_score": 0.0,
                    "lexical_score": None,
                    "semantic_score": None,
                    "lexical_rank": None,
                    "semantic_rank": None,
                }

            entry = candidates[chunk_id]

            entry["fusion_score"] += weight / (RRF_K + rank)
            entry[f"{name}_score"] = item["score"]
            entry[f"{name}_rank"] = rank

    prefer_tests = wants_tests(question)

    for item in candidates.values():
        score = item["fusion_score"]

        if exact_symbol(question, item.get("symbol", "")):
            score *= 1.35

        test_file = is_test(item["path"])

        if test_file:
            score *= 1.15 if prefer_tests else 0.75
        elif not prefer_tests:
            score *= 1.10

        if item.get("kind") in {
            "function",
            "method",
            "async_function",
            "async_method",
        }:
            score *= 1.05

        score *= evidence_multiplier(question, item)

        item["score"] = round(score, 8)

        item["matched_by"] = [
            name for name in ("lexical", "semantic") if item[f"{name}_rank"] is not None
        ]

    ranked = sorted(
        candidates.values(),
        key=lambda item: (
            not symbol_match(question, item.get("symbol", "")),
            -item["score"],
            item["path"],
            item["start_line"],
            item["chunk_id"],
        ),
    )

    ranked = balanced_comparison_order(
        question,
        ranked,
        lambda item: item.get("symbol", ""),
    )

    selected = []

    for item in ranked:
        if any(overlap(item, previous) for previous in selected):
            continue

        selected.append(item)

        if len(selected) >= limit:
            break

    return selected
