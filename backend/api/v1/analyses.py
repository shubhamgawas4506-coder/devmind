from uuid import UUID

from fastapi import APIRouter, Depends

from backend.schemas.analysis import AnalysisDetails, AnalysisSummary
from backend.security.dependencies import (
    Database,
    require_auth,
    require_csrf,
)
from backend.services import analysis_service as service
from backend.services.repository_service import require_repository
from backend.services.workspace_service import require_workspace

router = APIRouter(
    prefix=("/workspaces/{workspace_id}/repositories/{repository_id}/analyses"),
    tags=["Repository Intelligence"],
)


def authorize_read(
    db,
    workspace_id,
    repository_id,
    auth,
):
    user, _ = auth

    require_workspace(
        db,
        workspace_id,
        user.id,
    )

    require_repository(
        db,
        workspace_id,
        repository_id,
    )


@router.post(
    "",
    response_model=AnalysisSummary,
    status_code=201,
)
def start_analysis(
    workspace_id: UUID,
    repository_id: UUID,
    db: Database,
    auth=Depends(require_csrf),
):
    user, _ = auth

    return service.run_analysis(
        db,
        workspace_id,
        repository_id,
        user.id,
    )


@router.get(
    "",
    response_model=list[AnalysisSummary],
)
def analysis_history(
    workspace_id: UUID,
    repository_id: UUID,
    db: Database,
    auth=Depends(require_auth),
):
    authorize_read(
        db,
        workspace_id,
        repository_id,
        auth,
    )

    return service.list_analyses(
        db,
        repository_id,
    )


@router.get(
    "/latest",
    response_model=AnalysisDetails,
)
def latest_analysis(
    workspace_id: UUID,
    repository_id: UUID,
    db: Database,
    auth=Depends(require_auth),
):
    authorize_read(
        db,
        workspace_id,
        repository_id,
        auth,
    )

    return service.get_analysis(
        db,
        repository_id,
    )


@router.get(
    "/{analysis_id}",
    response_model=AnalysisDetails,
)
def analysis_details(
    workspace_id: UUID,
    repository_id: UUID,
    analysis_id: UUID,
    db: Database,
    auth=Depends(require_auth),
):
    authorize_read(
        db,
        workspace_id,
        repository_id,
        auth,
    )

    return service.get_analysis(
        db,
        repository_id,
        analysis_id,
    )
