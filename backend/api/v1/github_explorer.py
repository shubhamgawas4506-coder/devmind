"""Authenticated, read-only GitHub explorer."""

from threading import BoundedSemaphore
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from starlette.concurrency import run_in_threadpool

from backend.security.dependencies import Database, require_csrf
from backend.security.rate_limit import RateLimiter
from backend.services.github_explorer import account, explore, inspect_github
from backend.services.github_service import GitHubImportError
from backend.services.workspace_service import require_workspace

router = APIRouter(
    prefix="/workspaces/{workspace_id}/github",
    tags=["GitHub Explorer"],
)

limiter = RateLimiter()
slots = BoundedSemaphore(2)


class ExplorerInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    resource: Literal[
        "account",
        "repository",
        "branches",
        "commits",
        "pulls",
        "issues",
        "pull_detail",
        "pull_files",
        "issue_detail",
        "compare",
    ]

    number: int | None = Field(default=None, ge=1, le=2147483647, strict=True)
    base: str | None = Field(default=None, max_length=40)
    head: str | None = Field(default=None, max_length=40)

    url: str = Field(default="", max_length=2048)
    token: SecretStr | None = Field(default=None, max_length=512)
    page: int = Field(default=1, ge=1, le=100, strict=True)


def run_explorer(db, workspace_id, user_id, payload):
    require_workspace(db, workspace_id, user_id)
    db.rollback()

    if not slots.acquire(blocking=False):
        raise HTTPException(503, "GitHub explorer is busy")

    try:
        token = payload.token.get_secret_value() if payload.token else None

        if payload.resource == "account":
            result = account(token)
        elif payload.resource in {
            "pull_detail",
            "pull_files",
            "issue_detail",
            "compare",
        }:
            result = inspect_github(
                payload.url,
                payload.resource,
                token,
                payload.page,
                payload.number,
                payload.base,
                payload.head,
            )
        else:
            result = explore(
                payload.url,
                payload.resource,
                token,
                payload.page,
            )

        require_workspace(db, workspace_id, user_id)
        return result

    except GitHubImportError as exc:
        raise HTTPException(422, str(exc)) from None

    except (AttributeError, TypeError):
        raise HTTPException(502, "Invalid GitHub response") from None

    finally:
        slots.release()


@router.post("/explore")
async def github_explore(
    workspace_id: UUID,
    request: Request,
    db: Database,
    auth=Depends(require_csrf),
):
    user_id = auth[0].id

    limiter.check(
        f"github-explorer:{user_id}",
        limit=20,
        window=60,
    )

    payload = await read_explorer_payload(request)

    return await run_in_threadpool(
        run_explorer,
        db,
        workspace_id,
        user_id,
        payload,
    )


async def read_explorer_payload(request):
    import asyncio

    from pydantic import ValidationError

    content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()

    if content_type != "application/json":
        raise HTTPException(415, "Expected JSON request")

    body = bytearray()

    try:
        async with asyncio.timeout(10):
            async for chunk in request.stream():
                if len(body) + len(chunk) > 8192:
                    raise HTTPException(413, "Request too large")
                body.extend(chunk)
    except TimeoutError:
        raise HTTPException(408, "Request timed out") from None

    try:
        return ExplorerInput.model_validate_json(bytes(body))
    except ValidationError as exc:
        allowed = {"resource", "url", "token", "page", "number", "base", "head"}
        errors = []

        for item in exc.errors(include_input=False):
            location = item.get("loc", ())
            field = location[0] if location else "request"

            if field not in allowed:
                field = "request"

            errors.append(f"{field}: {item['type']}")

        raise HTTPException(
            422,
            "Invalid GitHub request: " + "; ".join(errors),
        ) from None
