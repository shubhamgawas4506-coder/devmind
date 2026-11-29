from hashlib import sha256
from threading import BoundedSemaphore
from time import perf_counter

from fastapi import HTTPException
from sqlalchemy import delete, insert, select

from backend.ai.retrieval.chunking import (
    CHUNKER_VERSION,
    chunk_source,
)
from backend.models.knowledge import (
    RepositoryKnowledgeChunk,
    RepositoryKnowledgeIndex,
)
from backend.models.repository import Repository, RepositoryFile

INDEX_VERSION = CHUNKER_VERSION + "-1"

MAX_INDEX_CHUNKS = 6000
MAX_INDEX_BYTES = 16 * 1024 * 1024
MAX_INDEX_FILES = 1500
BATCH_SIZE = 100

INDEX_SLOTS = BoundedSemaphore(1)


def fingerprint(metadata):
    digest = sha256()

    digest.update(INDEX_VERSION.encode("utf-8"))

    for path, source_hash in sorted(metadata):
        digest.update(path.encode("utf-8"))
        digest.update(b"\0")
        digest.update(source_hash.encode("ascii"))
        digest.update(b"\0")

    return digest.hexdigest()


def index_status(db, repository_id):
    record = db.get(
        RepositoryKnowledgeIndex,
        repository_id,
    )

    if record is None:
        return {
            "repository_id": str(repository_id),
            "status": "not_indexed",
            "chunk_count": 0,
        }

    return {
        "repository_id": str(repository_id),
        "status": record.status,
        "version": record.version,
        "source_hash": record.source_hash,
        "file_count": record.file_count,
        "indexed_files": record.indexed_files,
        "chunk_count": record.chunk_count,
        "indexed_bytes": record.indexed_bytes,
        "limited_files": record.limited_files,
        "duration_ms": record.duration_ms,
        "indexed_at": record.indexed_at.isoformat(),
    }


def rebuild_index(db, repository_id, force=False):
    # The caller must authorize repository access first.
    # The caller owns the transaction and commits on success.

    if not INDEX_SLOTS.acquire(blocking=False):
        raise HTTPException(
            status_code=429,
            detail="Knowledge indexing capacity is busy",
            headers={"Retry-After": "10"},
        )

    try:
        return _rebuild(db, repository_id, force)

    finally:
        INDEX_SLOTS.release()


def _rebuild(db, repository_id, force):
    started = perf_counter()

    repository = db.scalar(
        select(Repository).where(Repository.id == repository_id).with_for_update()
    )

    if repository is None:
        raise HTTPException(
            status_code=404,
            detail="Repository not found",
        )

    db.flush()

    metadata = db.execute(
        select(
            RepositoryFile.path,
            RepositoryFile.sha256,
        )
        .where(RepositoryFile.repository_id == repository_id)
        .order_by(RepositoryFile.path)
        .limit(MAX_INDEX_FILES + 1)
    ).all()

    source_hash = fingerprint(metadata)

    current = db.get(
        RepositoryKnowledgeIndex,
        repository_id,
    )

    if (
        current is not None
        and current.source_hash == source_hash
        and current.version == INDEX_VERSION
        and not force
    ):
        return index_status(db, repository_id)

    if current is not None:
        db.execute(
            delete(RepositoryKnowledgeChunk).where(
                RepositoryKnowledgeChunk.repository_id == repository_id
            )
        )

        db.delete(current)
        db.flush()

    record = RepositoryKnowledgeIndex(
        repository_id=repository_id,
        version=INDEX_VERSION,
        source_hash=source_hash,
        status="building",
        file_count=repository.file_count,
        indexed_files=0,
        chunk_count=0,
        indexed_bytes=0,
        limited_files=0,
        duration_ms=0,
    )

    db.add(record)
    db.flush()

    batch = []
    capacity_reached = False

    for path, file_hash in metadata[:MAX_INDEX_FILES]:
        content = db.scalar(
            select(RepositoryFile.content).where(
                RepositoryFile.repository_id == repository_id,
                RepositoryFile.path == path,
            )
        )

        if content is None:
            record.limited_files += 1
            continue

        result = chunk_source(path, content)

        file_limited = result.truncated

        for chunk in result.chunks:
            size = len(chunk.content.encode("utf-8"))

            if (
                record.chunk_count >= MAX_INDEX_CHUNKS
                or record.indexed_bytes + size > MAX_INDEX_BYTES
            ):
                capacity_reached = True
                file_limited = True
                break

            row = chunk.to_dict()

            row["repository_id"] = repository_id
            row["source_hash"] = file_hash

            batch.append(row)

            record.chunk_count += 1
            record.indexed_bytes += size

            if len(batch) >= BATCH_SIZE:
                db.execute(
                    insert(RepositoryKnowledgeChunk),
                    batch,
                )
                batch.clear()

        record.indexed_files += 1

        if file_limited:
            record.limited_files += 1

        if capacity_reached:
            break

    if batch:
        db.execute(
            insert(RepositoryKnowledgeChunk),
            batch,
        )

    record.status = (
        "partial"
        if (
            capacity_reached
            or record.limited_files
            or record.indexed_files < repository.file_count
        )
        else "ready"
    )

    record.duration_ms = int((perf_counter() - started) * 1000)

    db.flush()
    db.refresh(record)

    return index_status(db, repository_id)
