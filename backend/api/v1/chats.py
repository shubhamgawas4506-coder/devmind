"""Authenticated private Assistant conversation endpoints."""

from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from starlette.concurrency import run_in_threadpool

from backend.api.v1.ai import read_payload
from backend.schemas.chat import ChatAsk, ChatCreate, ChatRename
from backend.security.dependencies import (
    Database,
    require_auth,
    require_csrf,
)
from backend.security.rate_limit import RateLimiter
from backend.services import chat_service

router = APIRouter(
    prefix="/workspaces/{workspace_id}/assistant/chats",
    tags=["Assistant Conversations"],
)


@router.get("")
def history(
    workspace_id: UUID,
    db: Database,
    auth=Depends(require_auth),
):
    user, _ = auth

    return {
        "conversations": chat_service.list_chats(
            db,
            workspace_id,
            user.id,
        )
    }


@router.post("", status_code=201)
def create(
    workspace_id: UUID,
    payload: ChatCreate,
    db: Database,
    auth=Depends(require_csrf),
):
    user, _ = auth

    return chat_service.create_chat(
        db,
        workspace_id,
        user.id,
        payload,
    )


@router.get("/{session_id}")
def detail(
    workspace_id: UUID,
    session_id: UUID,
    db: Database,
    auth=Depends(require_auth),
):
    user, _ = auth

    return chat_service.get_chat(
        db,
        workspace_id,
        user.id,
        session_id,
    )


@router.patch("/{session_id}")
def rename(
    workspace_id: UUID,
    session_id: UUID,
    payload: ChatRename,
    db: Database,
    auth=Depends(require_csrf),
):
    user, _ = auth

    return chat_service.rename_chat(
        db,
        workspace_id,
        user.id,
        session_id,
        payload,
    )


@router.delete("/{session_id}", status_code=204)
def remove(
    workspace_id: UUID,
    session_id: UUID,
    db: Database,
    auth=Depends(require_csrf),
):
    user, _ = auth

    chat_service.delete_chat(
        db,
        workspace_id,
        user.id,
        session_id,
    )

    return Response(status_code=204)


message_limiter = RateLimiter()


@router.post("/{session_id}/messages", status_code=201)
async def send(
    workspace_id: UUID,
    session_id: UUID,
    request: Request,
    db: Database,
    auth=Depends(require_csrf),
):
    user, _ = auth
    user_id = user.id

    message_limiter.check(str(user_id), limit=10, window=60)
    message_limiter.check("global", limit=30, window=60)

    payload = await read_payload(request, ChatAsk)

    return await run_in_threadpool(
        chat_service.send_message,
        db,
        workspace_id,
        user_id,
        session_id,
        payload,
    )
