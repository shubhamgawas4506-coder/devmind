from typing import Annotated
from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    UploadFile,
)

from backend.analysis.archive_reader import read_archive
from backend.analysis.source_policy import MAX_ARCHIVE_BYTES
from backend.schemas.repository import (
    RepositoryFileContent,
    RepositoryFileResponse,
    RepositoryImportResponse,
    RepositoryResponse,
    RepositoryStatistics,
    RepositoryUpdate,
)
from backend.security.dependencies import (
    Database,
    require_auth,
    require_csrf,
)
from backend.security.rate_limit import RateLimiter, repository_import_limiter
from backend.services import repository_service as service
from backend.services.knowledge_service import (
    index_status,
    rebuild_index,
)
from backend.services.workspace_service import require_workspace

router = APIRouter(
    prefix="/workspaces/{workspace_id}/repositories",
    tags=["Repositories"],
)

WRITERS = {"owner", "admin", "member"}
MANAGERS = {"owner", "admin"}


@router.post(
    "/import/zip",
    response_model=RepositoryImportResponse,
    status_code=201,
)
def import_zip(
    workspace_id: UUID,
    db: Database,
    file: Annotated[UploadFile, File()],
    name: Annotated[str, Form(min_length=2, max_length=150)],
    description: Annotated[str, Form(max_length=2000)] = "",
    auth=Depends(require_csrf),
):
    user, _ = auth

    require_workspace(db, workspace_id, user.id, WRITERS)

    repository_import_limiter.check(
        f"repository-import:{user.id}",
        limit=5,
        window=60,
    )

    if not (file.filename or "").lower().endswith(".zip"):
        raise HTTPException(
            status_code=415,
            detail="Only ZIP archives are supported",
        )

    try:
        data = file.file.read(MAX_ARCHIVE_BYTES + 1)
    finally:
        file.file.close()

    if len(data) > MAX_ARCHIVE_BYTES:
        raise HTTPException(
            status_code=413,
            detail="Archive too large",
        )

    try:
        snapshot = read_archive(data)
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail="Invalid or unsupported archive",
        ) from exc

    require_workspace(
        db,
        workspace_id,
        user.id,
        WRITERS,
        lock=True,
    )

    repository = service.create_repository(
        db,
        workspace_id,
        user.id,
        name,
        description,
        snapshot,
    )

    return {
        "repository": repository,
        "skipped_files": snapshot.skipped_files,
    }


@router.get("", response_model=list[RepositoryResponse])
def repositories(
    workspace_id: UUID,
    db: Database,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    auth=Depends(require_auth),
):
    user, _ = auth
    require_workspace(db, workspace_id, user.id)

    return service.list_repositories(db, workspace_id, limit, offset)


@router.get(
    "/{repository_id}",
    response_model=RepositoryResponse,
)
def repository_details(
    workspace_id: UUID,
    repository_id: UUID,
    db: Database,
    auth=Depends(require_auth),
):
    user, _ = auth
    require_workspace(db, workspace_id, user.id)

    return service.require_repository(db, workspace_id, repository_id)


@router.patch(
    "/{repository_id}",
    response_model=RepositoryResponse,
)
def edit_repository(
    workspace_id: UUID,
    repository_id: UUID,
    payload: RepositoryUpdate,
    db: Database,
    auth=Depends(require_csrf),
):
    user, _ = auth

    require_workspace(db, workspace_id, user.id, WRITERS, lock=True)

    repository = service.require_repository(db, workspace_id, repository_id)

    return service.update_repository(db, repository, payload)


@router.delete("/{repository_id}")
def remove_repository(
    workspace_id: UUID,
    repository_id: UUID,
    db: Database,
    auth=Depends(require_csrf),
):
    user, _ = auth

    require_workspace(db, workspace_id, user.id, MANAGERS, lock=True)

    repository = service.require_repository(db, workspace_id, repository_id)

    service.delete_repository(db, repository)

    return {"message": "Repository deleted"}


@router.get(
    "/{repository_id}/files",
    response_model=list[RepositoryFileResponse],
)
def repository_files(
    workspace_id: UUID,
    repository_id: UUID,
    db: Database,
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
    offset: Annotated[int, Query(ge=0)] = 0,
    auth=Depends(require_auth),
):
    user, _ = auth
    require_workspace(db, workspace_id, user.id)

    repository = service.require_repository(db, workspace_id, repository_id)

    return service.list_files(db, repository.id, limit, offset)


@router.get(
    "/{repository_id}/files/{file_id}",
    response_model=RepositoryFileContent,
)
def source_file(
    workspace_id: UUID,
    repository_id: UUID,
    file_id: UUID,
    db: Database,
    auth=Depends(require_auth),
):
    user, _ = auth
    require_workspace(db, workspace_id, user.id)

    repository = service.require_repository(db, workspace_id, repository_id)

    return service.require_file(db, repository.id, file_id)


@router.get(
    "/{repository_id}/statistics",
    response_model=RepositoryStatistics,
)
def statistics(
    workspace_id: UUID,
    repository_id: UUID,
    db: Database,
    auth=Depends(require_auth),
):
    user, _ = auth
    require_workspace(db, workspace_id, user.id)

    repository = service.require_repository(db, workspace_id, repository_id)

    return service.get_statistics(db, repository)


knowledge_limiter = RateLimiter()


@router.get("/{repository_id}/knowledge")
def knowledge_status(
    workspace_id: UUID,
    repository_id: UUID,
    db: Database,
    auth=Depends(require_auth),
):
    user, _ = auth

    require_workspace(db, workspace_id, user.id)

    service.require_repository(
        db,
        workspace_id,
        repository_id,
    )

    return index_status(db, repository_id)


@router.post("/{repository_id}/knowledge/rebuild")
def rebuild_knowledge(
    workspace_id: UUID,
    repository_id: UUID,
    db: Database,
    force: bool = False,
    auth=Depends(require_csrf),
):
    user, _ = auth

    require_workspace(
        db,
        workspace_id,
        user.id,
        WRITERS,
        lock=True,
    )

    service.require_repository(
        db,
        workspace_id,
        repository_id,
    )

    knowledge_limiter.check(
        f"knowledge:{user.id}",
        limit=3,
        window=60,
    )

    result = rebuild_index(
        db,
        repository_id,
        force=force,
    )

    db.commit()

    return result
