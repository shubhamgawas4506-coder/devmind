"""Bounded retrieval of static symbol relationships."""

from collections import defaultdict

from backend.ai.retrieval.evidence_policy import evidence_policy
from backend.ai.retrieval.hybrid import is_test, wants_tests
from backend.ai.retrieval.symbol_policy import (
    focus_sources,
    strict_relationship,
)

MAX_SYMBOLS = 5000
MAX_EDGES = 3000
MAX_RELATIONSHIPS = 12
MAX_SUPPORTING = 3
MAX_EXCERPT = 1200


def related_symbols(graph, primary, question):
    if not isinstance(graph, dict):
        return []

    if graph.get("status") not in {"completed", "partial"}:
        return []

    symbols = graph.get("symbols", [])
    edges = graph.get("edges", [])

    if (
        not isinstance(symbols, list)
        or not isinstance(edges, list)
        or len(symbols) > MAX_SYMBOLS
        or len(edges) > MAX_EDGES
    ):
        return []

    by_id = {}
    by_location = defaultdict(list)

    for item in symbols:
        if not isinstance(item, dict):
            continue

        if not all(isinstance(item.get(key), str) for key in ("id", "path", "symbol")):
            continue

        by_id[item["id"]] = item

        by_location[(item["path"], item["symbol"])].append(item["id"])

    seeds = []

    for item in focus_sources(question, primary)[:5]:
        matches = by_location.get(
            (item.get("path"), item.get("symbol")),
            [],
        )

        if len(matches) == 1:
            seeds.append(matches[0])

    seeds = list(dict.fromkeys(seeds))

    if not seeds:
        return []

    seed_set = set(seeds)
    candidates = []

    relations = {
        "calls": ("callee", "caller"),
        "constructs": ("constructed_class", "constructor_caller"),
        "inherits": ("base_class", "subclass"),
    }

    incoming_first = evidence_policy(question)["incoming_first"]

    for edge in edges:
        if not isinstance(edge, dict):
            continue

        source = edge.get("source")
        target = edge.get("target")
        relation = edge.get("relationship")
        line = edge.get("line")

        if (
            not isinstance(source, str)
            or not isinstance(target, str)
            or not isinstance(relation, str)
            or source not in by_id
            or target not in by_id
            or relation not in relations
            or not isinstance(line, int)
            or line < 1
            or source == target
        ):
            continue

        if source in seed_set and target not in seed_set:
            anchor = source
            related = target
            direction = relations[relation][0]
            priority = 1 if incoming_first else 0

        elif target in seed_set and source not in seed_set:
            anchor = target
            related = source
            direction = relations[relation][1]
            priority = 0 if incoming_first else 1

        else:
            continue

        if not strict_relationship(question, direction):
            continue

        item = by_id[related]

        if is_test(item["path"]) and not wants_tests(question):
            continue

        candidates.append(
            {
                "symbol_id": related,
                "symbol": item["symbol"],
                "path": item["path"],
                "definition_line": item.get("line", 1),
                "related_to_symbol": anchor,
                "relationship": direction,
                "edge_relationship": relation,
                "evidence_path": by_id[source]["path"],
                "evidence_line": line,
                "confidence": "static_candidate",
                "priority": priority,
                "seed_rank": seeds.index(anchor),
            }
        )

    candidates.sort(
        key=lambda item: (
            item["priority"],
            item["seed_rank"],
            item["symbol_id"],
            item["evidence_line"],
        )
    )

    selected = []
    seen = set()

    for item in candidates:
        key = item["symbol_id"]

        if key in seen:
            continue

        seen.add(key)
        selected.append(item)

        if len(selected) >= MAX_RELATIONSHIPS:
            break

    return selected


def select_symbol_context(documents, relationships, primary):
    seen = {item.get("chunk_id") for item in primary}

    by_location = defaultdict(list)

    for document in documents:
        by_location[(document.path, document.symbol)].append(document)

    selected = []

    for relationship in relationships:
        matches = by_location.get(
            (
                relationship["path"],
                relationship["symbol"],
            ),
            [],
        )

        line = relationship["definition_line"]

        matches = sorted(
            matches,
            key=lambda item: (
                not (item.start_line <= line <= item.end_line),
                abs(item.start_line - line),
                item.chunk_id,
            ),
        )

        for document in matches:
            if document.chunk_id in seen:
                continue

            excerpt = document.content[:MAX_EXCERPT]

            if not excerpt.strip():
                continue

            selected.append(
                {
                    **relationship,
                    "chunk_id": document.chunk_id,
                    "kind": document.kind,
                    "start_line": document.start_line,
                    "end_line": min(
                        document.end_line,
                        document.start_line + excerpt.count("\n"),
                    ),
                    "excerpt": excerpt,
                    "context_role": "supporting_symbol",
                }
            )

            seen.add(document.chunk_id)
            break

        if len(selected) >= MAX_SUPPORTING:
            break

    return selected
