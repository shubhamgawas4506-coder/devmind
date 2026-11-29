"""Authorized dependency expansion using stored static analysis."""

from sqlalchemy import select

from backend.ai.retrieval.bm25 import SearchDocument, search
from backend.ai.retrieval.dependency_context import (
    related_paths,
    select_context,
)
from backend.ai.retrieval.evidence_policy import evidence_policy
from backend.ai.retrieval.symbol_context import (
    related_symbols,
    select_symbol_context,
)
from backend.ai.retrieval.symbol_policy import focus_sources
from backend.analysis.orchestrator import ENGINE_VERSION
from backend.models.analysis import RepositoryAnalysis
from backend.models.knowledge import RepositoryKnowledgeChunk
from backend.services.hybrid_service import snapshot
from backend.services.repository_service import require_repository
from backend.services.workspace_service import require_workspace

MAX_CONTEXT_CANDIDATES = 300


def expand_context(
    db,
    workspace_id,
    repository_id,
    user_id,
    question,
    indexed,
    report,
):
    require_workspace(db, workspace_id, user_id)
    require_repository(db, workspace_id, repository_id)

    if indexed is None:
        return None

    indexed = dict(indexed)
    expected = indexed.pop("_index_snapshot", None)

    primary = indexed["sources"]

    if not primary:
        return {
            **indexed,
            "dependency_context": [],
            "dependency_status": "no_primary_sources",
        }

    before = snapshot(db, repository_id)

    if before is None or (expected is not None and expected != before):
        return {
            **indexed,
            "sources": [],
            "dependency_context": [],
            "symbol_context": [],
            "dependency_status": "index_changed",
            "symbol_status": "index_changed",
        }

    if report.get("engine_version") != ENGINE_VERSION:
        return {
            **indexed,
            "dependency_context": [],
            "dependency_status": "analysis_required",
        }

    latest = db.execute(
        select(
            RepositoryAnalysis.created_at,
            RepositoryAnalysis.status,
            RepositoryAnalysis.result,
        )
        .where(RepositoryAnalysis.repository_id == repository_id)
        .order_by(
            RepositoryAnalysis.created_at.desc(),
            RepositoryAnalysis.id.desc(),
        )
        .limit(1)
    ).first()

    if (
        latest is None
        or latest.status not in {"completed", "partial"}
        or latest.created_at < before[2]
    ):
        return {
            **indexed,
            "dependency_context": [],
            "dependency_status": "analysis_refresh_required",
        }

    report = latest.result

    if report.get("engine_version") != ENGINE_VERSION:
        return {
            **indexed,
            "dependency_context": [],
            "symbol_context": [],
            "dependency_status": "analysis_required",
        }

    symbol_relationships = related_symbols(
        report.get("symbol_graph"),
        primary,
        question,
    )

    relationships = related_paths(
        report.get("architecture"),
        focus_sources(question, primary),
        question,
    )

    if not relationships and not symbol_relationships:
        return {
            **indexed,
            "dependency_context": [],
            "dependency_status": "no_related_paths",
        }

    chunk = RepositoryKnowledgeChunk

    rows = db.execute(
        select(
            chunk.chunk_id,
            chunk.path,
            chunk.symbol,
            chunk.kind,
            chunk.start_line,
            chunk.end_line,
            chunk.content,
        )
        .where(
            chunk.repository_id == repository_id,
            chunk.path.in_(
                sorted({item["path"] for item in relationships + symbol_relationships})
            ),
        )
        .order_by(
            chunk.path,
            chunk.start_line,
            chunk.chunk_id,
        )
        .limit(MAX_CONTEXT_CANDIDATES)
    ).all()

    db.rollback()

    documents = [SearchDocument(*row) for row in rows]

    matches = search(
        question,
        documents,
        limit=20,
    )

    symbol_support = select_symbol_context(
        documents,
        symbol_relationships,
        primary,
    )

    policy = evidence_policy(question)

    if policy["prefer_dependencies"]:
        supporting = select_context(
            matches,
            relationships,
            primary,
        )[:2]

        used = {item["chunk_id"] for item in supporting}

        symbol_support = [
            item for item in symbol_support if item["chunk_id"] not in used
        ][: policy["symbol_budget"]]

        if not symbol_support:
            supporting = select_context(
                matches,
                relationships,
                primary,
            )[:3]

    else:
        supporting = select_context(
            matches,
            relationships,
            primary + symbol_support,
        )

        supporting = supporting[: max(0, 3 - len(symbol_support))]

    require_workspace(db, workspace_id, user_id)
    require_repository(db, workspace_id, repository_id)

    if snapshot(db, repository_id) != before:
        return {
            **indexed,
            "sources": [],
            "dependency_context": [],
            "symbol_context": [],
            "dependency_status": "index_changed",
            "symbol_status": "index_changed",
        }

    return {
        **indexed,
        "dependency_context": supporting,
        "symbol_context": symbol_support,
        "symbol_status": ("expanded" if symbol_support else "no_related_symbols"),
        "dependency_status": ("expanded" if supporting else "no_relevant_dependencies"),
    }
