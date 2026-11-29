"""Read-only indexed context selection for authorized code reviews."""

from sqlalchemy import select

from backend.ai.retrieval.citations import (
    relationship_location,
    verify_excerpt,
    verify_location,
)
from backend.models.analysis import RepositoryAnalysis
from backend.services.dependency_context_service import expand_context
from backend.services.hybrid_service import snapshot
from backend.services.repository_service import require_repository
from backend.services.retrieval_service import search_repository
from backend.services.workspace_service import require_workspace

MAX_QUERIES = 2
MAX_MATCHES = 6

DEFAULT_QUERY = (
    "function validation authentication authorization "
    "database error handling input security"
)

QUERY_BY_CATEGORY = {
    "security": (
        "authentication authorization validation input security execution database"
    ),
    "quality": ("function exception error handling validation return resource"),
}


def build_queries(result):
    queries = []

    for finding in result["findings"][:8]:
        query = QUERY_BY_CATEGORY.get(finding.get("category"))

        if query and query not in queries:
            queries.append(query)

        if len(queries) >= MAX_QUERIES:
            break

    return queries or [DEFAULT_QUERY]


def verified_matches(items, sources):
    selected = []
    seen = set()

    for item in items:
        path = item.get("path")

        if path not in sources:
            continue

        if not verify_excerpt(item, sources[path]):
            continue

        key = (
            path,
            item["start_line"],
            item["end_line"],
        )

        if key in seen:
            continue

        seen.add(key)

        selected.append(
            {
                "path": path,
                "start_line": item["start_line"],
                "end_line": item["end_line"],
            }
        )

        if len(selected) >= MAX_MATCHES:
            break

    return selected


def verified_support(expanded, sources):
    """Accept only current, in-scope supporting source locations."""

    items = []

    for group in ("symbol_context", "dependency_context"):
        for item in expanded.get(group, []):
            path = item.get("path")

            if path not in sources:
                continue

            evidence_path, evidence_line = relationship_location(item, group)

            if not verify_location(evidence_path, evidence_line, sources):
                continue

            if not verify_excerpt(item, sources[path]):
                continue

            items.append(item)

    return items


def expand_review_matches(
    db,
    workspace_id,
    repository_id,
    user_id,
    sources,
    primary,
    before,
):
    """Reuse bounded static relationship retrieval."""

    if not primary:
        return [], "no_primary_sources"

    report = db.scalar(
        select(RepositoryAnalysis.result)
        .where(RepositoryAnalysis.repository_id == repository_id)
        .order_by(
            RepositoryAnalysis.created_at.desc(),
            RepositoryAnalysis.id.desc(),
        )
        .limit(1)
    )

    if not isinstance(report, dict):
        return [], "analysis_required"

    expanded = expand_context(
        db,
        workspace_id,
        repository_id,
        user_id,
        "Explain execution flow and related functions",
        {
            "sources": primary[:5],
            "_index_snapshot": before,
        },
        report,
    )

    if expanded is None:
        return [], "graph_unavailable"

    if (
        expanded.get("dependency_status") == "index_changed"
        or expanded.get("symbol_status") == "index_changed"
    ):
        return [], "index_changed"

    supporting = verified_support(expanded, sources)

    return supporting[:3], ("expanded" if supporting else "no_verified_relationships")


def retrieve_review_context(
    db,
    workspace_id,
    repository_id,
    user_id,
    sources,
    result,
    scope,
):
    if scope == "diff":
        return [], "diff_scope_preserved"

    require_workspace(db, workspace_id, user_id)
    require_repository(db, workspace_id, repository_id)

    before = snapshot(db, repository_id)

    if before is None:
        db.rollback()
        return [], "not_indexed"

    items = []

    for query in build_queries(result):
        indexed = search_repository(
            db,
            workspace_id,
            repository_id,
            user_id,
            query,
            limit=10,
        )

        if indexed is not None:
            items.extend(indexed["sources"])

    db.rollback()

    require_workspace(db, workspace_id, user_id)
    require_repository(db, workspace_id, repository_id)

    if snapshot(db, repository_id) != before:
        db.rollback()
        return [], "index_changed"

    primary = [
        item
        for item in items
        if item.get("path") in sources and verify_excerpt(item, sources[item["path"]])
    ]

    supporting, graph_status = expand_review_matches(
        db,
        workspace_id,
        repository_id,
        user_id,
        sources,
        primary,
        before,
    )

    db.rollback()

    require_workspace(db, workspace_id, user_id)
    require_repository(db, workspace_id, repository_id)

    if graph_status == "index_changed" or snapshot(db, repository_id) != before:
        db.rollback()
        return [], "index_changed"

    if supporting:
        # Reserve room for relationship evidence instead of
        # allowing lexical matches to consume every slot.
        lexical = verified_matches(primary, sources)[:3]
        selected = verified_matches(
            supporting + primary,
            sources,
        )

        ordered = lexical + selected
        unique = []
        seen = set()

        for item in ordered:
            key = (
                item["path"],
                item["start_line"],
                item["end_line"],
            )

            if key not in seen:
                seen.add(key)
                unique.append(item)

        graph_locations = {
            (item["path"], item["start_line"], item["end_line"])
            for item in verified_matches(supporting, sources)
        }

        selected = [
            {
                **item,
                "context_kind": (
                    "graph"
                    if (
                        item["path"],
                        item["start_line"],
                        item["end_line"],
                    )
                    in graph_locations
                    else "lexical"
                ),
            }
            for item in unique[:MAX_MATCHES]
        ]
        status = "persistent_bm25_graph"

    else:
        selected = verified_matches(primary, sources)
        status = "persistent_bm25" if selected else "no_verified_matches"

    db.rollback()

    return selected, status
