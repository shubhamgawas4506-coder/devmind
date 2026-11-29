"""Non-executing repository patch validation."""

import ast
import difflib
import hashlib
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy import func, select
from starlette.concurrency import run_in_threadpool

from backend.api.v1.ai import read_payload
from backend.models.patch import EngineeringPatch
from backend.models.repository import RepositoryFile
from backend.security.dependencies import Database, require_auth, require_csrf
from backend.security.rate_limit import RateLimiter
from backend.services.dependency_advisories import (
    collect_dependencies,
    query_osv,
)
from backend.services.patch_generation import (
    PatchGenerationInput,
    generate_patch,
)
from backend.services.repository_service import require_repository
from backend.services.workspace_service import require_workspace

router = APIRouter(
    prefix="/workspaces/{workspace_id}/repositories/{repository_id}",
    tags=["Patch Workspace"],
)

limiter = RateLimiter()


class PatchInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    file_id: UUID
    original_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    modified: str = Field(max_length=60000, strict=True)


def validate_change(path, original, modified):
    if max(len(original), len(modified)) > 60000:
        raise ValueError("Source exceeds patch size limit")

    if "\x00" in modified:
        raise ValueError("Invalid source")

    if any(c in path for c in "\r\n\t"):
        raise ValueError("Unsupported source path")

    original = original.replace("\r\n", "\n").replace("\r", "\n")
    modified = modified.replace("\r\n", "\n").replace("\r", "\n")

    if max(len(original.splitlines()), len(modified.splitlines())) > 2000:
        raise ValueError("Source exceeds patch line limit")

    validation = "not_supported"
    error = None

    if path.lower().endswith(".py"):
        try:
            ast.parse(modified)
            compile(modified, path, "exec")
            validation = "passed"
        except (SyntaxError, ValueError, RecursionError, OverflowError) as exc:
            validation = "failed"
            error = (
                f"Python syntax validation failed at line "
                f"{getattr(exc, 'lineno', None) or 'unknown'}"
            )

    lines = difflib.unified_diff(
        original.splitlines(keepends=True),
        modified.splitlines(keepends=True),
        fromfile=f"a/{path}",
        tofile=f"b/{path}",
    )

    parts = []
    for line in lines:
        parts.append(line)
        if not line.endswith("\n"):
            parts.append("\n\\ No newline at end of file\n")

    diff = "".join(parts)

    return {
        "path": path,
        "changed": bool(diff),
        "diff": diff,
        "blocks": [
            {
                "start": i1,
                "end": i2,
                "before": "".join(original.splitlines(keepends=True)[i1:i2]),
                "after": "".join(modified.splitlines(keepends=True)[j1:j2]),
            }
            for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(
                None,
                original.splitlines(keepends=True),
                modified.splitlines(keepends=True),
            ).get_opcodes()
            if tag != "equal"
        ],
        "validation": validation,
        "error": error,
        "added": sum(
            line.startswith("+") and not line.startswith("+++")
            for line in diff.splitlines()
        ),
        "removed": sum(
            line.startswith("-") and not line.startswith("---")
            for line in diff.splitlines()
        ),
        "executed": False,
        "applied": False,
    }


def validate_repository_patch(db, workspace_id, repository_id, user_id, payload):
    require_workspace(db, workspace_id, user_id)
    require_repository(db, workspace_id, repository_id)

    row = db.scalar(
        select(RepositoryFile).where(
            RepositoryFile.id == payload.file_id,
            RepositoryFile.repository_id == repository_id,
        )
    )

    if row is None:
        raise HTTPException(status_code=404, detail="Source not found")

    original = row.content
    path = row.path
    digest = hashlib.sha256(original.encode("utf-8")).hexdigest()

    if digest != payload.original_hash:
        raise HTTPException(status_code=409, detail="Source changed")

    db.rollback()

    try:
        result = validate_change(path, original, payload.modified)
    except ValueError:
        raise HTTPException(status_code=422, detail="Patch limits exceeded") from None

    require_workspace(db, workspace_id, user_id)
    require_repository(db, workspace_id, repository_id)

    current = db.scalar(
        select(RepositoryFile.content).where(
            RepositoryFile.id == payload.file_id,
            RepositoryFile.repository_id == repository_id,
        )
    )

    if current != original:
        raise HTTPException(status_code=409, detail="Source changed")

    return result


@router.post("/patch-preview")
async def preview(
    workspace_id: UUID,
    repository_id: UUID,
    request: Request,
    db: Database,
    auth=Depends(require_csrf),
):
    user_id = auth[0].id
    limiter.check(f"patch:{user_id}", limit=10, window=60)
    payload = await read_payload(request, PatchInput)

    return await run_in_threadpool(
        validate_repository_patch,
        db,
        workspace_id,
        repository_id,
        user_id,
        payload,
    )


class GeneratePatchInput(PatchGenerationInput):
    file_id: UUID
    original_hash: str = Field(pattern=r"^[a-f0-9]{64}$")


def generate_repository_patch(db, workspace_id, repository_id, user_id, payload):
    def load():
        require_workspace(db, workspace_id, user_id)
        require_repository(db, workspace_id, repository_id)

        row = db.scalar(
            select(RepositoryFile).where(
                RepositoryFile.id == payload.file_id,
                RepositoryFile.repository_id == repository_id,
            )
        )

        if row is None:
            raise HTTPException(404, "Source not found")

        content = row.content
        path = row.path

        if hashlib.sha256(content.encode("utf-8")).hexdigest() != payload.original_hash:
            raise HTTPException(409, "Source changed")

        db.rollback()
        return path, content

    path, original = load()

    def revalidate():
        if load() != (path, original):
            raise HTTPException(409, "Source changed")

    proposal = generate_patch(path, original, payload, revalidate)

    try:
        validation = validate_change(path, original, proposal["modified"])
    except ValueError:
        raise HTTPException(422, "Generated patch exceeds validation limits") from None

    revalidate()

    return {
        **proposal,
        "preview": validation,
    }


@router.post("/patch-generate")
async def generate(
    workspace_id: UUID,
    repository_id: UUID,
    request: Request,
    db: Database,
    auth=Depends(require_csrf),
):
    user_id = auth[0].id
    limiter.check(f"generate-patch:{user_id}", limit=3, window=60)
    payload = await read_payload(request, GeneratePatchInput)

    return await run_in_threadpool(
        generate_repository_patch,
        db,
        workspace_id,
        repository_id,
        user_id,
        payload,
    )


def patch_query(repository_id, user_id):
    return select(EngineeringPatch).where(
        EngineeringPatch.repository_id == repository_id,
        EngineeringPatch.created_by == user_id,
    )


def serialize_patch(row, include_source=False):
    result = {
        "id": str(row.id),
        "file_id": str(row.file_id),
        "path": row.path,
        "original_hash": row.original_hash,
        "validation": row.validation,
        "created_at": row.created_at.isoformat(),
    }

    if include_source:
        result["modified"] = row.modified

    return result


def save_repository_patch(db, workspace_id, repository_id, user_id, payload):
    report = validate_repository_patch(
        db, workspace_id, repository_id, user_id, payload
    )

    if not report["changed"] or report["validation"] == "failed":
        raise HTTPException(422, "Patch must contain valid changes")

    require_workspace(db, workspace_id, user_id, lock=True)
    require_repository(db, workspace_id, repository_id)

    row = db.scalar(
        select(RepositoryFile).where(
            RepositoryFile.id == payload.file_id,
            RepositoryFile.repository_id == repository_id,
        )
    )

    if row is None:
        raise HTTPException(404, "Source not found")

    if hashlib.sha256(row.content.encode("utf-8")).hexdigest() != payload.original_hash:
        raise HTTPException(409, "Source changed")

    count = db.scalar(
        select(func.count())
        .select_from(EngineeringPatch)
        .where(
            EngineeringPatch.repository_id == repository_id,
            EngineeringPatch.created_by == user_id,
        )
    )

    if count >= 50:
        raise HTTPException(409, "Patch history limit reached; delete an older patch")

    patch = EngineeringPatch(
        repository_id=repository_id,
        created_by=user_id,
        file_id=payload.file_id,
        path=row.path,
        original_hash=payload.original_hash,
        modified=payload.modified,
        validation=report["validation"],
    )

    db.add(patch)
    db.commit()
    db.refresh(patch)

    return serialize_patch(patch)


@router.get("/patch-history")
def list_patches(
    workspace_id: UUID,
    repository_id: UUID,
    db: Database,
    auth=Depends(require_auth),
):
    user_id = auth[0].id
    require_workspace(db, workspace_id, user_id)
    require_repository(db, workspace_id, repository_id)

    rows = db.scalars(
        patch_query(repository_id, user_id)
        .order_by(EngineeringPatch.created_at.desc())
        .limit(50)
    ).all()

    return {"patches": [serialize_patch(row) for row in rows]}


@router.post("/patch-history", status_code=201)
async def save_patch(
    workspace_id: UUID,
    repository_id: UUID,
    request: Request,
    db: Database,
    auth=Depends(require_csrf),
):
    user_id = auth[0].id
    limiter.check(f"save-patch:{user_id}", limit=10, window=60)
    payload = await read_payload(request, PatchInput)

    return await run_in_threadpool(
        save_repository_patch,
        db,
        workspace_id,
        repository_id,
        user_id,
        payload,
    )


@router.get("/patch-history/{patch_id}")
def get_patch(
    workspace_id: UUID,
    repository_id: UUID,
    patch_id: UUID,
    db: Database,
    auth=Depends(require_auth),
):
    user_id = auth[0].id
    require_workspace(db, workspace_id, user_id)
    require_repository(db, workspace_id, repository_id)

    row = db.scalar(
        patch_query(repository_id, user_id).where(EngineeringPatch.id == patch_id)
    )

    if row is None:
        raise HTTPException(404, "Patch not found")

    return serialize_patch(row, include_source=True)


@router.delete("/patch-history/{patch_id}", status_code=204)
def delete_patch(
    workspace_id: UUID,
    repository_id: UUID,
    patch_id: UUID,
    db: Database,
    auth=Depends(require_csrf),
):
    user_id = auth[0].id
    require_workspace(db, workspace_id, user_id, lock=True)
    require_repository(db, workspace_id, repository_id)

    row = db.scalar(
        patch_query(repository_id, user_id)
        .where(EngineeringPatch.id == patch_id)
        .with_for_update()
    )

    if row is None:
        raise HTTPException(404, "Patch not found")

    db.delete(row)
    db.commit()


class AdvisoryInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    allow_external: StrictBool = False


def scan_dependencies(db, workspace_id, repository_id, user_id, payload):
    if not payload.allow_external:
        raise HTTPException(403, "External advisory lookup consent required")

    require_workspace(db, workspace_id, user_id)
    require_repository(db, workspace_id, repository_id)

    rows = db.execute(
        select(RepositoryFile.path, RepositoryFile.content)
        .where(RepositoryFile.repository_id == repository_id)
        .order_by(RepositoryFile.path)
        .limit(1500)
    ).all()

    packages, skipped, limited = collect_dependencies(dict(rows))
    db.rollback()

    try:
        results = query_osv(packages)
    except (OSError, ValueError, TypeError, AttributeError, RecursionError):
        raise HTTPException(503, "OSV advisory lookup unavailable") from None

    require_workspace(db, workspace_id, user_id)
    require_repository(db, workspace_id, repository_id)

    return {
        "provider": "OSV",
        "checked": len(results),
        "skipped": skipped,
        "limited": limited or any(item["pagination_required"] for item in results),
        "packages": results,
        "exploitability_verified": False,
        "ai_calls": 0,
    }


@router.post("/dependency-advisories")
async def dependency_advisories(
    workspace_id: UUID,
    repository_id: UUID,
    request: Request,
    db: Database,
    auth=Depends(require_csrf),
):
    user_id = auth[0].id
    limiter.check(f"advisories:{user_id}", limit=3, window=60)
    payload = await read_payload(request, AdvisoryInput)

    return await run_in_threadpool(
        scan_dependencies,
        db,
        workspace_id,
        repository_id,
        user_id,
        payload,
    )
