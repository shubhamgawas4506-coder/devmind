from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.models import User, Workspace, WorkspaceMember
from backend.schemas.workspace import MemberResponse, WorkspaceResponse


def serialize_workspace(workspace, role):
    return WorkspaceResponse(
        id=workspace.id,
        name=workspace.name,
        description=workspace.description,
        created_by=workspace.created_by,
        created_at=workspace.created_at,
        updated_at=workspace.updated_at,
        role=role,
    )


def serialize_member(member, user):
    return MemberResponse(
        user_id=user.id,
        email=user.email,
        display_name=user.display_name,
        role=member.role,
        created_at=member.created_at,
    )


def create_workspace(db: Session, user, payload):
    workspace = Workspace(
        name=payload.name,
        description=payload.description,
        created_by=user.id,
    )

    db.add(workspace)
    db.flush()

    membership = WorkspaceMember(
        workspace_id=workspace.id,
        user_id=user.id,
        role="owner",
    )

    db.add(membership)
    db.commit()
    db.refresh(workspace)

    return serialize_workspace(workspace, "owner")


def list_workspaces(db: Session, user):
    rows = db.execute(
        select(Workspace, WorkspaceMember.role)
        .join(
            WorkspaceMember,
            WorkspaceMember.workspace_id == Workspace.id,
        )
        .where(WorkspaceMember.user_id == user.id)
        .order_by(Workspace.created_at.desc())
    ).all()

    return [serialize_workspace(workspace, role) for workspace, role in rows]


def require_workspace(
    db: Session,
    workspace_id,
    user_id,
    roles=None,
    lock=False,
):
    query = select(Workspace).where(Workspace.id == workspace_id)

    if lock:
        query = query.with_for_update()

    workspace = db.scalar(query)

    if workspace is None:
        raise HTTPException(status_code=404)

    member = db.scalar(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == user_id,
        )
    )

    if member is None:
        raise HTTPException(status_code=404)

    if roles is not None and member.role not in roles:
        raise HTTPException(status_code=403)

    return workspace, member


def update_workspace(db, workspace, payload):
    changes = payload.model_dump(exclude_unset=True)

    for field, value in changes.items():
        if value is not None:
            setattr(workspace, field, value)

    db.commit()
    db.refresh(workspace)

    return workspace


def delete_workspace(db, workspace):
    db.delete(workspace)
    db.commit()


def list_members(db, workspace_id):
    rows = db.execute(
        select(WorkspaceMember, User)
        .join(User, User.id == WorkspaceMember.user_id)
        .where(WorkspaceMember.workspace_id == workspace_id)
        .order_by(WorkspaceMember.created_at)
    ).all()

    return [serialize_member(member, user) for member, user in rows]


def check_role_assignment(actor, role):
    if role == "owner":
        raise HTTPException(status_code=403)

    if actor.role == "admin" and role == "admin":
        raise HTTPException(status_code=403)


def add_member(db, workspace, actor, payload):
    check_role_assignment(actor, payload.role)

    user = db.scalar(
        select(User).where(
            User.email == str(payload.email).lower(),
            User.is_active.is_(True),
        )
    )

    if user is None:
        raise HTTPException(status_code=404)

    member = WorkspaceMember(
        workspace_id=workspace.id,
        user_id=user.id,
        role=payload.role,
    )

    db.add(member)

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409) from None

    db.refresh(member)

    return serialize_member(member, user)


def get_target_member(db, workspace_id, user_id):
    member = db.scalar(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == user_id,
        )
    )

    if member is None:
        raise HTTPException(status_code=404)

    return member


def protect_target(actor, target):
    if target.role == "owner":
        raise HTTPException(status_code=403)

    if actor.role == "admin" and target.role == "admin":
        raise HTTPException(status_code=403)


def update_member(db, workspace, actor, user_id, role):
    target = get_target_member(db, workspace.id, user_id)

    protect_target(actor, target)
    check_role_assignment(actor, role)

    target.role = role

    db.commit()
    db.refresh(target)

    user = db.get(User, user_id)

    return serialize_member(target, user)


def remove_member(db, workspace, actor, user_id):
    target = get_target_member(db, workspace.id, user_id)

    protect_target(actor, target)

    db.delete(target)
    db.commit()
