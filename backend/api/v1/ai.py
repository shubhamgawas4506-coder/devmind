"""Authenticated, bounded AI inference endpoints."""

import asyncio
from threading import BoundedSemaphore

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from backend.ai.providers.contracts import ProviderError
from backend.ai.providers.router import RoutingError
from backend.schemas.ai import (
    AIEmbeddingRequest,
    AIGenerationRequest,
)
from backend.security.dependencies import (
    Database,
    require_auth,
    require_csrf,
)
from backend.security.rate_limit import RateLimiter
from backend.services import ai_service
from backend.services.lite_service import LiteQuestion, enhance

router = APIRouter(prefix="/ai", tags=["AI Intelligence"])

MAX_BODY_BYTES = 128 * 1024

user_limiter = RateLimiter()
ip_limiter = RateLimiter()
global_limiter = RateLimiter()

REQUEST_SLOTS = BoundedSemaphore(2)


async def read_payload(request, schema):
    content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()

    if content_type != "application/json":
        raise HTTPException(status_code=415)

    declared = request.headers.get("content-length")

    if declared is not None:
        try:
            length = int(declared)
        except ValueError:
            raise HTTPException(status_code=400) from None

        if length < 0:
            raise HTTPException(status_code=400)

        if length > MAX_BODY_BYTES:
            raise HTTPException(status_code=413)

    body = bytearray()

    try:
        async with asyncio.timeout(10):
            async for chunk in request.stream():
                if len(body) + len(chunk) > MAX_BODY_BYTES:
                    raise HTTPException(status_code=413)

                body.extend(chunk)

    except TimeoutError:
        raise HTTPException(status_code=408) from None

    try:
        return schema.model_validate_json(bytes(body))

    except ValidationError:
        # Never return submitted prompts in validation errors.
        raise HTTPException(status_code=422) from None


def check_limits(request, user):
    ip = request.client.host if request.client else "unknown"

    user_limiter.check(str(user.id), limit=4, window=60)
    ip_limiter.check(ip, limit=12, window=60)
    global_limiter.check("inference", limit=20, window=60)


def provider_error(error):
    code = error.code

    if code in {
        "cloud_consent_required",
        "no_eligible_provider",
        "provider_disabled",
        "provider_not_configured",
    }:
        status = 403

    elif code in {
        "router_busy",
        "local_busy",
        "rate_limited",
    }:
        status = 429

    elif code in {
        "empty_input",
        "input_limit_exceeded",
        "output_limit_exceeded",
        "local_input_limit_exceeded",
        "local_output_limit_exceeded",
        "invalid_request",
        "unsupported_provider",
    }:
        status = 422

    elif code in {
        "timeout",
        "routing_budget_exhausted",
    }:
        status = 504

    else:
        status = 503

    payload = {
        "error": {
            "code": code,
            "message": "AI request could not be completed.",
        }
    }

    if isinstance(error, RoutingError):
        payload["error"]["attempts"] = [
            attempt.model_dump() for attempt in error.attempts
        ]

    headers = {"Cache-Control": "no-store"}

    if status == 429:
        headers["Retry-After"] = "60"

    return JSONResponse(
        status_code=status,
        content=payload,
        headers=headers,
    )


async def execute(request, db, auth, schema, operation):
    user, _ = auth

    check_limits(request, user)

    if not REQUEST_SLOTS.acquire(blocking=False):
        raise HTTPException(
            status_code=429,
            headers={"Retry-After": "10"},
        )

    try:
        payload = await read_payload(request, schema)

        # Release the authentication transaction before inference.
        db.rollback()

        try:
            return await run_in_threadpool(operation, payload)

        except ProviderError as error:
            return provider_error(error)

    finally:
        REQUEST_SLOTS.release()


@router.get("/providers")
def providers(auth=Depends(require_auth)):
    return ai_service.provider_dashboard()


@router.post("/generate")
async def generate(
    request: Request,
    db: Database,
    auth=Depends(require_csrf),
):
    return await execute(
        request,
        db,
        auth,
        AIGenerationRequest,
        ai_service.generate,
    )


@router.post("/embeddings")
async def embeddings(
    request: Request,
    db: Database,
    auth=Depends(require_csrf),
):
    return await execute(
        request,
        db,
        auth,
        AIEmbeddingRequest,
        ai_service.embeddings,
    )


@router.post("/lite/chat")
async def lite_chat(
    request: Request,
    db: Database,
    auth=Depends(require_csrf),
):
    return await execute(
        request,
        db,
        auth,
        LiteQuestion,
        enhance,
    )
