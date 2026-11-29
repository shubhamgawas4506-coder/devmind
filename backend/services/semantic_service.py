from threading import BoundedSemaphore

from sqlalchemy import func, or_, select, update

from backend.ai.providers.contracts import ProviderError
from backend.ai.providers.embeddings import EmbeddingRequest
from backend.ai.providers.local_embeddings import (
    embed_local,
    local_model_available,
)
from backend.ai.providers.local_resources import available_ram_mb
from backend.ai.retrieval.bm25 import SearchDocument
from backend.ai.retrieval.semantic import (
    DIMENSIONS,
    embedding_key,
    embedding_text,
    encode_vector,
    rank_vectors,
)
from backend.core.config import settings
from backend.models.knowledge import (
    RepositoryKnowledgeChunk,
    RepositoryKnowledgeIndex,
)
from backend.models.repository import Repository
from backend.services.knowledge_service import INDEX_VERSION
from backend.services.repository_service import require_repository
from backend.services.workspace_service import require_workspace

BATCH_SIZE = 8
SEMANTIC_SLOTS = BoundedSemaphore(1)

Chunk = RepositoryKnowledgeChunk


def current_key(config):
    if not config.hf_local_enabled:
        raise ProviderError(
            "huggingface",
            "provider_disabled",
        )

    if not local_model_available(config):
        raise ProviderError(
            "huggingface",
            "provider_not_configured",
        )

    try:
        return embedding_key(config)
    except OSError:
        raise ProviderError(
            "huggingface",
            "model_unavailable",
        ) from None


def valid_index(db, repository_id):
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

    return record


def semantic_status(db, repository_id, key):
    record = valid_index(db, repository_id)

    if record is None:
        return {
            "status": "not_indexed",
            "total": 0,
            "embedded": 0,
            "remaining": 0,
        }

    count = db.scalar(
        select(func.count())
        .select_from(Chunk)
        .where(
            Chunk.repository_id == repository_id,
            Chunk.embedding_key == key,
            Chunk.embedding.is_not(None),
        )
    )

    total = record.chunk_count

    return {
        "status": ("ready" if count == total else "partial" if count else "pending"),
        "total": total,
        "embedded": count,
        "remaining": max(0, total - count),
    }


def build_batch(db, repository_id, config=settings):
    # Administrative/local operation.
    # Do not expose directly to untrusted API callers.
    if not SEMANTIC_SLOTS.acquire(blocking=False):
        raise ProviderError(
            "huggingface",
            "semantic_busy",
            True,
        )

    try:
        return _build_batch(
            db,
            repository_id,
            config,
        )
    finally:
        SEMANTIC_SLOTS.release()


def _build_batch(db, repository_id, config):
    key = current_key(config)

    record = valid_index(db, repository_id)

    if record is None:
        db.rollback()
        return {
            "status": "not_indexed",
            "processed": 0,
        }

    source_hash = record.source_hash

    rows = db.execute(
        select(
            Chunk.chunk_id,
            Chunk.path,
            Chunk.symbol,
            Chunk.kind,
            Chunk.start_line,
            Chunk.end_line,
            Chunk.content,
            Chunk.content_hash,
        )
        .where(
            Chunk.repository_id == repository_id,
            or_(
                Chunk.embedding.is_(None),
                Chunk.embedding_key.is_(None),
                Chunk.embedding_key != key,
            ),
        )
        .order_by(
            Chunk.path,
            Chunk.start_line,
            Chunk.chunk_id,
        )
        .limit(BATCH_SIZE)
    ).all()

    db.rollback()

    if not rows:
        return {
            **semantic_status(db, repository_id, key),
            "processed": 0,
        }

    documents = [SearchDocument(*row[:7]) for row in rows]

    # This is strictly local inference.
    # Existing RAM gate and semaphore are preserved.
    result = embed_local(
        EmbeddingRequest(texts=[embedding_text(document) for document in documents]),
        config,
    )

    if result.dimensions != DIMENSIONS or len(result.vectors) != len(documents):
        raise ProviderError(
            "huggingface",
            "invalid_response",
        )

    vectors = [encode_vector(vector) for vector in result.vectors]

    if current_key(config) != key:
        raise ProviderError(
            "huggingface",
            "model_changed",
        )

    # Coordinate with the knowledge index rebuild lock.
    repository = db.scalar(
        select(Repository.id).where(Repository.id == repository_id).with_for_update()
    )

    record = valid_index(db, repository_id)

    if repository is None or record is None or record.source_hash != source_hash:
        db.rollback()
        return {
            "status": "index_changed",
            "processed": 0,
        }

    processed = 0

    for row, vector in zip(rows, vectors, strict=True):
        changed = db.execute(
            update(Chunk)
            .where(
                Chunk.repository_id == repository_id,
                Chunk.chunk_id == row.chunk_id,
                Chunk.content_hash == row.content_hash,
            )
            .values(
                embedding=vector,
                embedding_key=key,
            )
        )

        processed += changed.rowcount

    db.commit()

    return {
        **semantic_status(db, repository_id, key),
        "processed": processed,
        "duration_ms": result.duration_ms,
    }


def search_semantic(
    db,
    workspace_id,
    repository_id,
    user_id,
    question,
    config=settings,
    limit=5,
):
    require_workspace(db, workspace_id, user_id)

    require_repository(db, workspace_id, repository_id)

    record = valid_index(db, repository_id)

    if record is None:
        return {
            "status": "not_indexed",
            "sources": [],
        }

    source_hash = record.source_hash

    try:
        key = current_key(config)

        status = semantic_status(db, repository_id, key)

        db.rollback()

        if not status["embedded"]:
            return {
                "status": "not_embedded",
                "sources": [],
            }

        result = embed_local(
            EmbeddingRequest(texts=[question[:1000]]),
            config,
        )

        if current_key(config) != key:
            raise ProviderError(
                "huggingface",
                "model_changed",
            )

    except ProviderError as exc:
        db.rollback()

        return {
            "status": "unavailable",
            "reason": exc.code,
            "sources": [],
            "diagnostics": {
                "available_ram_mb": available_ram_mb(),
                "minimum_ram_mb": config.hf_local_min_ram_mb,
                "fallback": "keyword",
                "cloud_used": False,
            },
        }

    require_workspace(db, workspace_id, user_id)

    require_repository(db, workspace_id, repository_id)

    record = valid_index(db, repository_id)

    if record is None or record.source_hash != source_hash:
        return {
            "status": "index_changed",
            "sources": [],
        }

    rows = db.execute(
        select(
            Chunk.chunk_id,
            Chunk.path,
            Chunk.symbol,
            Chunk.kind,
            Chunk.start_line,
            Chunk.end_line,
            Chunk.content,
            Chunk.embedding,
        )
        .where(
            Chunk.repository_id == repository_id,
            Chunk.embedding_key == key,
            Chunk.embedding.is_not(None),
        )
        .order_by(Chunk.chunk_id)
        .limit(6000)
    ).all()

    db.rollback()

    candidates = [(SearchDocument(*row[:7]), row.embedding) for row in rows]

    matches = rank_vectors(
        result.vectors[0],
        candidates,
        limit=limit,
    )

    require_workspace(db, workspace_id, user_id)

    require_repository(db, workspace_id, repository_id)

    record = valid_index(db, repository_id)

    if record is None or record.source_hash != source_hash:
        return {
            "status": "index_changed",
            "sources": [],
        }

    return {
        "status": status["status"],
        "retrieval": "local_semantic",
        "embedded_chunks": len(candidates),
        "sources": matches,
        "api_calls": 0,
    }
