from uuid import UUID

from fastapi import APIRouter, Depends

from backend.schemas.auth import MessageResponse
from backend.schemas.workspace import (
    MemberCreate,
    MemberResponse,
    MemberUpdate,
    WorkspaceCreate,
    WorkspaceResponse,
    WorkspaceUpdate,
)
from backend.security.dependencies import (
    Database,
    require_auth,
    require_csrf,
)
from backend.services import workspace_service as service

router = APIRouter(
    prefix="/workspaces",
    tags=["Workspaces"],
)

MANAGERS = {"owner", "admin"}


@router.post(
    "",
    response_model=WorkspaceResponse,
    status_code=201,
)
def create_workspace(
    payload: WorkspaceCreate,
    db: Database,
    auth=Depends(require_csrf),
):
    user, _ = auth

    return service.create_workspace(db, user, payload)


@router.get("", response_model=list[WorkspaceResponse])
def list_workspaces(
    db: Database,
    auth=Depends(require_auth),
):
    user, _ = auth

    return service.list_workspaces(db, user)


@router.get(
    "/{workspace_id}",
    response_model=WorkspaceResponse,
)
def get_workspace(
    workspace_id: UUID,
    db: Database,
    auth=Depends(require_auth),
):
    user, _ = auth

    workspace, member = service.require_workspace(db, workspace_id, user.id)

    return service.serialize_workspace(workspace, member.role)


@router.patch(
    "/{workspace_id}",
    response_model=WorkspaceResponse,
)
def update_workspace(
    workspace_id: UUID,
    payload: WorkspaceUpdate,
    db: Database,
    auth=Depends(require_csrf),
):
    user, _ = auth

    workspace, member = service.require_workspace(
        db, workspace_id, user.id, MANAGERS, lock=True
    )

    workspace = service.update_workspace(db, workspace, payload)

    return service.serialize_workspace(workspace, member.role)


@router.delete(
    "/{workspace_id}",
    response_model=MessageResponse,
)
def delete_workspace(
    workspace_id: UUID,
    db: Database,
    auth=Depends(require_csrf),
):
    user, _ = auth

    workspace, _ = service.require_workspace(
        db, workspace_id, user.id, {"owner"}, lock=True
    )

    service.delete_workspace(db, workspace)

    return MessageResponse(message="Workspace deleted")


@router.get(
    "/{workspace_id}/members",
    response_model=list[MemberResponse],
)
def list_members(
    workspace_id: UUID,
    db: Database,
    auth=Depends(require_auth),
):
    user, _ = auth

    service.require_workspace(db, workspace_id, user.id, MANAGERS)

    return service.list_members(db, workspace_id)


@router.post(
    "/{workspace_id}/members",
    response_model=MemberResponse,
    status_code=201,
)
def add_member(
    workspace_id: UUID,
    payload: MemberCreate,
    db: Database,
    auth=Depends(require_csrf),
):
    user, _ = auth

    workspace, actor = service.require_workspace(
        db, workspace_id, user.id, MANAGERS, lock=True
    )

    return service.add_member(db, workspace, actor, payload)


@router.patch(
    "/{workspace_id}/members/{user_id}",
    response_model=MemberResponse,
)
def update_member(
    workspace_id: UUID,
    user_id: UUID,
    payload: MemberUpdate,
    db: Database,
    auth=Depends(require_csrf),
):
    user, _ = auth

    workspace, actor = service.require_workspace(
        db, workspace_id, user.id, MANAGERS, lock=True
    )

    return service.update_member(db, workspace, actor, user_id, payload.role)


@router.delete(
    "/{workspace_id}/members/{user_id}",
    response_model=MessageResponse,
)
def remove_member(
    workspace_id: UUID,
    user_id: UUID,
    db: Database,
    auth=Depends(require_csrf),
):
    user, _ = auth

    workspace, actor = service.require_workspace(
        db, workspace_id, user.id, MANAGERS, lock=True
    )

    service.remove_member(db, workspace, actor, user_id)

    return MessageResponse(message="Member removed")
