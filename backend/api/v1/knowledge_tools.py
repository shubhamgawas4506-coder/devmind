"""Authenticated documentation and engineering memory endpoints."""

from threading import BoundedSemaphore
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from backend.analysis.documentation import build_documentation
from backend.api.v1.ai import read_payload
from backend.models.repository import RepositoryFile
from backend.schemas.memory import MemoryPayload
from backend.security.dependencies import Database, require_auth, require_csrf
from backend.security.rate_limit import RateLimiter
from backend.services import memory_service
from backend.services.repository_service import require_repository
from backend.services.workspace_service import require_workspace

router = APIRouter(
    prefix="/workspaces/{workspace_id}/repositories/{repository_id}",
    tags=["Documentation and Memory"],
)

documentation_slots = BoundedSemaphore(1)
limiter = RateLimiter()


@router.get("/documentation")
def documentation(
    workspace_id: UUID,
    repository_id: UUID,
    db: Database,
    auth=Depends(require_auth),
):
    user, _ = auth
    user_id = user.id

    require_workspace(db, workspace_id, user_id)
    require_repository(db, workspace_id, repository_id)

    limiter.check(f"documentation:{user_id}", limit=5, window=60)

    if not documentation_slots.acquire(blocking=False):
        raise HTTPException(status_code=429, detail="Documentation engine busy")

    try:
        rows = db.execute(
            select(RepositoryFile.path, RepositoryFile.content)
            .where(RepositoryFile.repository_id == repository_id)
            .order_by(RepositoryFile.path)
            .limit(1501)
        ).all()

        db.rollback()

        result = build_documentation(rows[:1500])
        result["summary"]["limited"] |= len(rows) > 1500

        require_workspace(db, workspace_id, user_id)
        require_repository(db, workspace_id, repository_id)

        return result

    finally:
        documentation_slots.release()


@router.get("/memory")
def list_memory(
    workspace_id: UUID,
    repository_id: UUID,
    db: Database,
    auth=Depends(require_auth),
):
    return memory_service.list_memories(db, workspace_id, repository_id, auth[0].id)


@router.post("/memory", status_code=201)
async def create_memory(
    workspace_id: UUID,
    repository_id: UUID,
    request: Request,
    db: Database,
    auth=Depends(require_csrf),
):
    user_id = auth[0].id
    limiter.check(f"memory:{user_id}", limit=30, window=60)
    payload = await read_payload(request, MemoryPayload)

    return await run_in_threadpool(
        memory_service.create_memory,
        db,
        workspace_id,
        repository_id,
        user_id,
        payload,
    )


@router.patch("/memory/{memory_id}")
async def update_memory(
    workspace_id: UUID,
    repository_id: UUID,
    memory_id: UUID,
    request: Request,
    db: Database,
    auth=Depends(require_csrf),
):
    user_id = auth[0].id
    limiter.check(f"memory:{user_id}", limit=30, window=60)
    payload = await read_payload(request, MemoryPayload)

    return await run_in_threadpool(
        memory_service.update_memory,
        db,
        workspace_id,
        repository_id,
        user_id,
        memory_id,
        payload,
    )


@router.delete("/memory/{memory_id}", status_code=204)
def delete_memory(
    workspace_id: UUID,
    repository_id: UUID,
    memory_id: UUID,
    db: Database,
    auth=Depends(require_csrf),
):
    user_id = auth[0].id
    limiter.check(f"memory:{user_id}", limit=30, window=60)

    memory_service.delete_memory(db, workspace_id, repository_id, user_id, memory_id)

    return Response(status_code=204)
