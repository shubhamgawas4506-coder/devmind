from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session, load_only

from backend.analysis.archive_reader import RepositorySnapshot
from backend.models.repository import Repository, RepositoryFile
from backend.schemas.repository import RepositoryUpdate
from backend.services.knowledge_service import rebuild_index

MAX_WORKSPACE_REPOSITORIES = 10
MAX_WORKSPACE_SOURCE_BYTES = 64 * 1024 * 1024


def require_repository(
    db: Session,
    workspace_id: UUID,
    repository_id: UUID,
) -> Repository:
    repository = db.scalar(
        select(Repository).where(
            Repository.id == repository_id,
            Repository.workspace_id == workspace_id,
        )
    )

    if repository is None:
        raise HTTPException(
            status_code=404,
            detail="Repository not found",
        )

    return repository


def list_repositories(
    db: Session,
    workspace_id: UUID,
    limit: int = 50,
    offset: int = 0,
):
    return list(
        db.scalars(
            select(Repository)
            .where(Repository.workspace_id == workspace_id)
            .order_by(
                Repository.created_at.desc(),
                Repository.id,
            )
            .limit(limit)
            .offset(offset)
        )
    )


def create_repository(
    db: Session,
    workspace_id: UUID,
    user_id: UUID,
    name: str,
    description: str,
    snapshot: RepositorySnapshot,
    source_type: str = "zip",
    source_url: str | None = None,
    branch: str | None = None,
):
    name = name.strip()
    description = description.strip()

    if not 2 <= len(name) <= 150:
        raise HTTPException(
            status_code=422,
            detail="Invalid repository name",
        )

    if len(description) > 2000:
        raise HTTPException(
            status_code=422,
            detail="Description too long",
        )

    count, used_bytes = db.execute(
        select(
            func.count(Repository.id),
            func.coalesce(func.sum(Repository.total_bytes), 0),
        ).where(Repository.workspace_id == workspace_id)
    ).one()

    if count >= MAX_WORKSPACE_REPOSITORIES:
        raise HTTPException(
            status_code=409,
            detail="Workspace repository limit reached",
        )

    if used_bytes + snapshot.total_bytes > MAX_WORKSPACE_SOURCE_BYTES:
        raise HTTPException(
            status_code=409,
            detail="Workspace storage limit reached",
        )

    repository = Repository(
        workspace_id=workspace_id,
        created_by=user_id,
        name=name,
        description=description,
        source_type=source_type,
        source_url=source_url,
        branch=branch,
        status="ready",
        file_count=len(snapshot.files),
        total_lines=snapshot.total_lines,
        total_bytes=snapshot.total_bytes,
    )

    db.add(repository)
    db.flush()

    for source in snapshot.files:
        db.add(
            RepositoryFile(
                repository_id=repository.id,
                path=source.path,
                language=source.language,
                size_bytes=source.size_bytes,
                line_count=source.line_count,
                sha256=source.sha256,
                content=source.content,
            )
        )

    db.flush()
    rebuild_index(db, repository.id)
    db.commit()
    db.refresh(repository)

    return repository


def update_repository(
    db: Session,
    repository: Repository,
    payload: RepositoryUpdate,
):
    changes = payload.model_dump(
        exclude_unset=True,
        exclude_none=True,
    )

    for key, value in changes.items():
        setattr(repository, key, value)

    db.commit()
    db.refresh(repository)

    return repository


def delete_repository(
    db: Session,
    repository: Repository,
):
    db.delete(repository)
    db.commit()


def list_files(
    db: Session,
    repository_id: UUID,
    limit: int = 200,
    offset: int = 0,
):
    return list(
        db.scalars(
            select(RepositoryFile)
            .options(
                load_only(
                    RepositoryFile.id,
                    RepositoryFile.repository_id,
                    RepositoryFile.path,
                    RepositoryFile.language,
                    RepositoryFile.size_bytes,
                    RepositoryFile.line_count,
                    RepositoryFile.sha256,
                )
            )
            .where(RepositoryFile.repository_id == repository_id)
            .order_by(RepositoryFile.path)
            .limit(limit)
            .offset(offset)
        )
    )


def require_file(
    db: Session,
    repository_id: UUID,
    file_id: UUID,
):
    source = db.scalar(
        select(RepositoryFile).where(
            RepositoryFile.repository_id == repository_id,
            RepositoryFile.id == file_id,
        )
    )

    if source is None:
        raise HTTPException(
            status_code=404,
            detail="Source file not found",
        )

    return source


def get_statistics(
    db: Session,
    repository: Repository,
):
    rows = db.execute(
        select(
            RepositoryFile.language,
            func.count(RepositoryFile.id),
            func.sum(RepositoryFile.line_count),
            func.sum(RepositoryFile.size_bytes),
        )
        .where(RepositoryFile.repository_id == repository.id)
        .group_by(RepositoryFile.language)
        .order_by(
            func.count(RepositoryFile.id).desc(),
            RepositoryFile.language,
        )
    ).all()

    return {
        "repository_id": repository.id,
        "file_count": repository.file_count,
        "total_lines": repository.total_lines,
        "total_bytes": repository.total_bytes,
        "languages": [
            {
                "language": language,
                "files": count,
                "lines": lines,
                "bytes": size,
            }
            for language, count, lines, size in rows
        ],
    }
