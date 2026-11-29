"""Authorized hybrid repository retrieval."""

from backend.ai.retrieval.hybrid import fuse
from backend.ai.retrieval.lite import tokens
from backend.ai.retrieval.symbol_policy import explicit_identifier
from backend.services.repository_service import require_repository
from backend.services.retrieval_service import search_repository
from backend.services.semantic_service import (
    search_semantic,
    valid_index,
)
from backend.services.workspace_service import require_workspace


def snapshot(db, repository_id):
    record = valid_index(db, repository_id)

    if record is None:
        return None

    return (
        record.source_hash,
        record.version,
        record.indexed_at,
        record.chunk_count,
    )


def search_hybrid(
    db,
    workspace_id,
    repository_id,
    user_id,
    question,
):
    require_workspace(db, workspace_id, user_id)
    require_repository(db, workspace_id, repository_id)

    before = snapshot(db, repository_id)

    lexical = search_repository(
        db,
        workspace_id,
        repository_id,
        user_id,
        question,
        limit=20,
    )

    if lexical is None:
        return None

    db.rollback()

    require_workspace(db, workspace_id, user_id)
    require_repository(db, workspace_id, repository_id)

    if before is None or snapshot(db, repository_id) != before:
        db.rollback()
        return None

    if not tokens(question):
        return {
            **lexical,
            "sources": lexical["sources"][:5],
            "semantic_status": "empty_query",
            "_index_snapshot": before,
        }

    if before is None or snapshot(db, repository_id) != before:
        db.rollback()
        return None

    if explicit_identifier(question) and not lexical["sources"]:
        if not lexical.get("scan_limited", False):
            return {
                **lexical,
                "sources": [],
                "semantic_status": "skipped",
                "semantic_skip_reason": "strict_identifier_no_match",
                "semantic_used": False,
                "api_calls": 0,
                "_index_snapshot": before,
            }

    db.rollback()

    semantic = search_semantic(
        db,
        workspace_id,
        repository_id,
        user_id,
        question,
        limit=20,
    )

    # Refresh transaction state before final validation.
    db.rollback()

    require_workspace(db, workspace_id, user_id)
    require_repository(db, workspace_id, repository_id)

    if snapshot(db, repository_id) != before:
        db.rollback()

        # Reject mixed-version evidence.
        return None

    status = semantic["status"]

    if status not in {"ready", "partial"}:
        return {
            **lexical,
            "sources": lexical["sources"][:5],
            "semantic_status": status,
            "semantic_reason": semantic.get("reason"),
            "semantic_diagnostics": semantic.get("diagnostics"),
            "semantic_used": False,
            "embedded_chunks": semantic.get("embedded_chunks"),
            "_index_snapshot": before,
        }

    matches = fuse(
        question,
        lexical["sources"],
        semantic["sources"],
    )

    semantic_used = any("semantic" in item["matched_by"] for item in matches)

    return {
        **lexical,
        "sources": matches,
        "retrieval": ("hybrid_rrf" if semantic_used else "persistent_bm25"),
        "semantic_status": status,
        "embedded_chunks": semantic.get("embedded_chunks", 0),
        "semantic_used": semantic_used,
        "api_calls": 0,
        "_index_snapshot": before,
    }
