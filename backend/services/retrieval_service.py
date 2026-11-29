from sqlalchemy import select

from backend.ai.retrieval.bm25 import (
    MAX_DOCUMENTS,
    SearchDocument,
    search,
)
from backend.models.knowledge import (
    RepositoryKnowledgeChunk,
    RepositoryKnowledgeIndex,
)
from backend.services.knowledge_service import INDEX_VERSION
from backend.services.repository_service import require_repository
from backend.services.workspace_service import require_workspace


def search_repository(
    db,
    workspace_id,
    repository_id,
    user_id,
    question,
    limit=5,
):
    require_workspace(db, workspace_id, user_id)

    require_repository(
        db,
        workspace_id,
        repository_id,
    )

    record = db.get(
        RepositoryKnowledgeIndex,
        repository_id,
    )

    if (
        record is None
        or record.version != INDEX_VERSION
        or record.status not in {"ready", "partial"}
    ):
        return None

    scanned_files = record.indexed_files
    limited = record.status == "partial"
    expected_chunks = record.chunk_count

    model = RepositoryKnowledgeChunk

    statement = (
        select(
            model.chunk_id,
            model.path,
            model.symbol,
            model.kind,
            model.start_line,
            model.end_line,
            model.content,
        )
        .where(model.repository_id == repository_id)
        .order_by(model.path, model.start_line, model.chunk_id)
        .limit(MAX_DOCUMENTS + 1)
        .execution_options(yield_per=100)
    )

    rows = db.execute(statement)

    documents = []

    try:
        for row in rows:
            if len(documents) >= MAX_DOCUMENTS:
                limited = True
                break

            documents.append(SearchDocument(*row))

    finally:
        rows.close()

    if len(documents) != expected_chunks:
        limited = True

    # Release database resources before ranking.
    db.rollback()

    matches = search(question, documents, limit=limit)

    # Recheck authorization before returning source code.
    require_workspace(db, workspace_id, user_id)

    require_repository(
        db,
        workspace_id,
        repository_id,
    )

    return {
        "sources": matches,
        "scanned_files": scanned_files,
        "scan_limited": limited,
        "retrieval": "persistent_bm25",
        "indexed_chunks": len(documents),
    }
