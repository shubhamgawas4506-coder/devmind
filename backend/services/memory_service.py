"""Private repository memory with explicit user-controlled persistence."""

from fastapi import HTTPException
from sqlalchemy import func, select

from backend.models.memory import EngineeringMemory
from backend.services.repository_service import require_repository
from backend.services.workspace_service import require_workspace

MAX_MEMORIES = 200


def serialize(item):
    return {
        "id": item.id,
        "repository_id": item.repository_id,
        "category": item.category,
        "title": item.title,
        "content": item.content,
        "created_at": item.created_at,
        "updated_at": item.updated_at,
    }


def authorize(db, workspace_id, repository_id, user_id, lock=False):
    require_workspace(db, workspace_id, user_id, lock=lock)
    require_repository(db, workspace_id, repository_id)


def scoped_query(repository_id, user_id):
    return select(EngineeringMemory).where(
        EngineeringMemory.repository_id == repository_id,
        EngineeringMemory.created_by == user_id,
    )


def list_memories(db, workspace_id, repository_id, user_id):
    authorize(db, workspace_id, repository_id, user_id)

    rows = db.scalars(
        scoped_query(repository_id, user_id)
        .order_by(EngineeringMemory.updated_at.desc(), EngineeringMemory.id)
        .limit(MAX_MEMORIES)
    ).all()

    return {"memories": [serialize(item) for item in rows]}


def create_memory(db, workspace_id, repository_id, user_id, payload):
    authorize(db, workspace_id, repository_id, user_id, lock=True)

    count = db.scalar(
        select(func.count(EngineeringMemory.id)).where(
            EngineeringMemory.repository_id == repository_id,
            EngineeringMemory.created_by == user_id,
        )
    )

    if count >= MAX_MEMORIES:
        raise HTTPException(status_code=409, detail="Memory limit reached")

    item = EngineeringMemory(
        repository_id=repository_id,
        created_by=user_id,
        **payload.model_dump(),
    )

    db.add(item)
    db.commit()
    db.refresh(item)
    return serialize(item)


def require_memory(db, repository_id, user_id, memory_id):
    item = db.scalar(
        scoped_query(repository_id, user_id)
        .where(EngineeringMemory.id == memory_id)
        .with_for_update()
    )

    if item is None:
        raise HTTPException(status_code=404, detail="Memory not found")

    return item


def update_memory(db, workspace_id, repository_id, user_id, memory_id, payload):
    authorize(db, workspace_id, repository_id, user_id, lock=True)
    item = require_memory(db, repository_id, user_id, memory_id)

    for key, value in payload.model_dump().items():
        setattr(item, key, value)

    db.commit()
    db.refresh(item)
    return serialize(item)


def delete_memory(db, workspace_id, repository_id, user_id, memory_id):
    authorize(db, workspace_id, repository_id, user_id, lock=True)
    item = require_memory(db, repository_id, user_id, memory_id)
    db.delete(item)
    db.commit()
