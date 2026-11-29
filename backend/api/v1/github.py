from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
)

from backend.schemas.github import GitHubImportRequest
from backend.schemas.repository import RepositoryImportResponse
from backend.security.dependencies import (
    Database,
    require_csrf,
)
from backend.security.rate_limit import repository_import_limiter
from backend.services import repository_service
from backend.services.github_service import (
    GitHubImportError,
    fetch_repository,
)
from backend.services.workspace_service import require_workspace

router = APIRouter(
    prefix="/workspaces/{workspace_id}/repositories",
    tags=["GitHub"],
)

WRITERS = {"owner", "admin", "member"}


@router.post(
    "/import/github",
    response_model=RepositoryImportResponse,
    status_code=201,
)
def import_github(
    workspace_id: UUID,
    payload: GitHubImportRequest,
    db: Database,
    auth=Depends(require_csrf),
):
    user, _ = auth
    user_id = user.id

    require_workspace(db, workspace_id, user_id, WRITERS)

    repository_import_limiter.check(
        f"repository-import:{user_id}",
        limit=5,
        window=60,
    )

    # Release the database connection before network I/O.
    db.rollback()

    token = payload.token.get_secret_value() if payload.token else None

    try:
        result = fetch_repository(
            payload.url,
            payload.branch,
            token,
        )
    except GitHubImportError as exc:
        from backend.core.logging import get_logger

        reason = str(exc)

        get_logger("github_import").warning(
            "GitHub import rejected: %s", reason
        )

        raise HTTPException(
            status_code=422,
            detail=reason,
        ) from None

    require_workspace(
        db,
        workspace_id,
        user_id,
        WRITERS,
        lock=True,
    )

    snapshot = result["snapshot"]

    repository = repository_service.create_repository(
        db=db,
        workspace_id=workspace_id,
        user_id=user_id,
        name=payload.name or result["name"],
        description=result["description"],
        snapshot=snapshot,
        source_type="github",
        source_url=result["source_url"],
        branch=result["branch"],
    )

    return {
        "repository": repository,
        "skipped_files": snapshot.skipped_files,
    }
