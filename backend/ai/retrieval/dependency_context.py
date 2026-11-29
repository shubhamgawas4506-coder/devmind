"""Bounded static dependency context selection."""

from collections import defaultdict, deque

from backend.ai.retrieval.evidence_policy import evidence_policy
from backend.ai.retrieval.hybrid import is_test, wants_tests

MAX_DEPTH = 2
MAX_PATHS = 12
MAX_EDGES = 50000
MAX_SUPPORTING = 3
MAX_CONTEXT_CHARS = 3600


def related_paths(architecture, sources, question):
    if not isinstance(architecture, dict):
        return []

    edges = architecture.get("edges", [])

    if not isinstance(edges, list) or len(edges) > MAX_EDGES:
        return []

    outgoing = defaultdict(list)
    incoming = defaultdict(list)

    for edge in edges:
        if not isinstance(edge, dict):
            continue

        source = edge.get("source")
        target = edge.get("target")
        line = edge.get("line")

        if (
            not isinstance(source, str)
            or not isinstance(target, str)
            or not isinstance(line, int)
            or line < 1
            or source == target
        ):
            continue

        outgoing[source].append((target, line))
        incoming[target].append((source, line))

    seeds = list(dict.fromkeys(item["path"] for item in sources))[:5]

    visited = set(seeds)
    queue = deque((path, 0) for path in seeds)
    selected = []

    while queue and len(selected) < MAX_PATHS:
        path, depth = queue.popleft()

        if depth >= MAX_DEPTH:
            continue

        neighbors = [
            (target, line, "imports") for target, line in sorted(outgoing[path])
        ] + [(target, line, "imported_by") for target, line in sorted(incoming[path])]

        if evidence_policy(question)["incoming_first"]:
            neighbors.sort(
                key=lambda item: (
                    item[2] != "imported_by",
                    item[0],
                    item[1],
                )
            )

        for target, line, relation in neighbors:
            if target in visited:
                continue

            if is_test(target) and not wants_tests(question):
                continue

            visited.add(target)

            selected.append(
                {
                    "path": target,
                    "related_to": path,
                    "relationship": relation,
                    "import_line": line,
                    "depth": depth + 1,
                    "confidence": "static_import",
                }
            )

            queue.append((target, depth + 1))

            if len(selected) >= MAX_PATHS:
                break

    return selected


def select_context(matches, relationships, primary):
    by_path = {item["path"]: item for item in relationships}

    seen = {item["chunk_id"] for item in primary}
    used_paths = {item["path"] for item in primary}

    selected = []
    remaining = MAX_CONTEXT_CHARS

    for item in matches:
        path = item["path"]

        if path not in by_path or path in used_paths or item["chunk_id"] in seen:
            continue

        excerpt = item["excerpt"][: min(1200, remaining)]

        if not excerpt.strip():
            continue

        selected.append(
            {
                **item,
                **by_path[path],
                "excerpt": excerpt,
                "end_line": min(
                    item["end_line"],
                    item["start_line"] + excerpt.count("\n"),
                ),
                "context_role": "supporting_dependency",
            }
        )

        seen.add(item["chunk_id"])
        used_paths.add(path)
        remaining -= len(excerpt)

        if len(selected) >= MAX_SUPPORTING or remaining <= 0:
            break

    return selected
