"""Repository-scoped code review endpoints."""

from uuid import UUID

from fastapi import APIRouter, Depends

from backend.schemas.review import ReviewRequest
from backend.security.dependencies import (
    Database,
    require_auth,
    require_csrf,
)
from backend.services.review_service import (
    get_review,
    list_reviews,
    review_source_hash,
    run_review,
)

router = APIRouter(
    prefix="/workspaces/{workspace_id}/repositories/{repository_id}/reviews",
    tags=["Code Reviews"],
)


@router.get("")
def review_history(
    workspace_id: UUID,
    repository_id: UUID,
    db: Database,
    auth=Depends(require_auth),
):
    user, _ = auth

    return {
        "reviews": list_reviews(
            db,
            workspace_id,
            repository_id,
            user.id,
        )
    }


@router.post("/source-hash")
def source_hash(
    workspace_id: UUID,
    repository_id: UUID,
    payload: ReviewRequest,
    db: Database,
    auth=Depends(require_csrf),
):
    user, _ = auth

    return review_source_hash(
        db,
        workspace_id,
        repository_id,
        user.id,
        payload,
    )


@router.get("/{review_id}")
def review_detail(
    workspace_id: UUID,
    repository_id: UUID,
    review_id: UUID,
    db: Database,
    auth=Depends(require_auth),
):
    user, _ = auth

    return get_review(
        db,
        workspace_id,
        repository_id,
        user.id,
        review_id,
    )


@router.post("", status_code=201)
def create_review(
    workspace_id: UUID,
    repository_id: UUID,
    payload: ReviewRequest,
    db: Database,
    auth=Depends(require_csrf),
):
    user, _ = auth

    return run_review(
        db,
        workspace_id,
        repository_id,
        user.id,
        payload,
    )
