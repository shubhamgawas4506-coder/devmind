"""Authorized static code reviews and bounded persistent history."""

from threading import BoundedSemaphore
from time import perf_counter

from fastapi import HTTPException
from sqlalchemy import delete, select

from backend.analysis.review_engine import (
    MAX_FILES,
    SEVERITY_ORDER,
    review_diff,
    review_sources,
    source_snapshot,
)
from backend.models.repository import Repository, RepositoryFile
from backend.models.review import CodeReview, ReviewFinding
from backend.security.rate_limit import RateLimiter
from backend.services.ai_review_service import enhance_review
from backend.services.repository_service import require_repository
from backend.services.review_context_service import retrieve_review_context
from backend.services.workspace_service import require_workspace

REVIEW_SLOTS = BoundedSemaphore(1)
REVIEW_LIMITER = RateLimiter()
MAX_HISTORY = 10
WRITERS = {"owner", "admin", "member"}


def authorize(db, workspace_id, repository_id, user_id, *, write=False):
    require_workspace(
        db,
        workspace_id,
        user_id,
        WRITERS if write else None,
    )

    return require_repository(
        db,
        workspace_id,
        repository_id,
    )


def load_sources(db, repository_id, payload):
    query = select(
        RepositoryFile.path,
        RepositoryFile.content,
    ).where(RepositoryFile.repository_id == repository_id)

    if payload.scope in {"files", "diff"}:
        query = query.where(RepositoryFile.path.in_(payload.paths))

    rows = db.execute(query.order_by(RepositoryFile.path).limit(MAX_FILES + 1)).all()

    sources = dict(rows)

    if payload.scope in {"files", "diff"}:
        if set(sources) != set(payload.paths):
            raise HTTPException(
                status_code=404,
                detail="Selected source file not found",
            )

    if not sources:
        raise HTTPException(
            status_code=422,
            detail="No source files available for review",
        )

    if len(sources) > MAX_FILES:
        raise HTTPException(
            status_code=422,
            detail="Review file limit exceeded",
        )

    return sources


def serialize_review(record):
    return {
        "id": record.id,
        "repository_id": record.repository_id,
        "created_by": record.created_by,
        "scope": record.scope,
        "status": record.status,
        "source_hash": record.source_hash,
        "engine_version": record.engine_version,
        "duration_ms": record.duration_ms,
        "scope_details": record.scope_details,
        "summary": record.summary,
        "created_at": record.created_at,
    }


def serialize_finding(record):
    return {
        "id": record.id,
        "review_id": record.review_id,
        "fingerprint": record.fingerprint,
        "source_fingerprint": record.source_fingerprint,
        "path": record.path,
        "rule_id": record.rule_id,
        "category": record.category,
        "severity": record.severity,
        "confidence": record.confidence,
        "origin": record.origin,
        "start_line": record.start_line,
        "end_line": record.end_line,
        "message": record.message,
        "remediation": record.remediation,
        "cwe": record.cwe,
    }


def list_reviews(db, workspace_id, repository_id, user_id):
    authorize(db, workspace_id, repository_id, user_id)

    records = db.scalars(
        select(CodeReview)
        .where(CodeReview.repository_id == repository_id)
        .order_by(
            CodeReview.created_at.desc(),
            CodeReview.id.desc(),
        )
        .limit(MAX_HISTORY)
    ).all()

    return [serialize_review(item) for item in records]


def get_review(
    db,
    workspace_id,
    repository_id,
    user_id,
    review_id,
):
    authorize(db, workspace_id, repository_id, user_id)

    record = db.scalar(
        select(CodeReview).where(
            CodeReview.id == review_id,
            CodeReview.repository_id == repository_id,
        )
    )

    if record is None:
        raise HTTPException(
            status_code=404,
            detail="Review not found",
        )

    findings = db.scalars(
        select(ReviewFinding).where(ReviewFinding.review_id == record.id)
    ).all()

    ordered = sorted(
        findings,
        key=lambda item: (
            SEVERITY_ORDER[item.severity],
            item.path,
            item.start_line,
            item.rule_id,
        ),
    )

    return {
        **serialize_review(record),
        "findings": [serialize_finding(item) for item in ordered],
    }


def run_review(
    db,
    workspace_id,
    repository_id,
    user_id,
    payload,
):
    authorize(
        db,
        workspace_id,
        repository_id,
        user_id,
        write=True,
    )

    REVIEW_LIMITER.check(
        f"review:{user_id}",
        limit=3,
        window=60,
    )

    if not REVIEW_SLOTS.acquire(blocking=False):
        raise HTTPException(
            status_code=429,
            detail="Review capacity is busy",
            headers={"Retry-After": "10"},
        )

    try:
        sources = load_sources(db, repository_id, payload)

        before = source_snapshot(sources)

        if payload.scope == "diff" and payload.expected_source_hash != before:
            raise HTTPException(
                status_code=409,
                detail="Current source fingerprint does not match",
            )

        db.rollback()

        started = perf_counter()

        try:
            if payload.scope == "diff":
                result = review_diff(sources, payload.before_sources)
            else:
                result = review_sources(sources)
        except ValueError:
            raise HTTPException(
                status_code=422,
                detail="Review resource or input limit exceeded",
            ) from None

        if payload.allow_cloud:

            def revalidate_cloud_access():
                authorize(
                    db,
                    workspace_id,
                    repository_id,
                    user_id,
                    write=True,
                )

                current_sources = load_sources(db, repository_id, payload)

                if source_snapshot(current_sources) != before:
                    raise HTTPException(
                        status_code=409,
                        detail="Repository changed before AI review",
                    )

                db.rollback()

            def retrieve_context(safe_sources):
                return retrieve_review_context(
                    db,
                    workspace_id,
                    repository_id,
                    user_id,
                    safe_sources,
                    result,
                    payload.scope,
                )

            result = enhance_review(
                payload,
                sources,
                result,
                revalidate=revalidate_cloud_access,
                retrieve_context=retrieve_context,
            )

        duration = round((perf_counter() - started) * 1000)

        require_workspace(
            db,
            workspace_id,
            user_id,
            WRITERS,
            lock=True,
        )

        repository = db.scalar(
            select(Repository)
            .where(
                Repository.id == repository_id,
                Repository.workspace_id == workspace_id,
            )
            .with_for_update()
        )

        if repository is None:
            raise HTTPException(status_code=404)

        current = load_sources(db, repository_id, payload)

        if source_snapshot(current) != before or result["source_hash"] != before:
            raise HTTPException(
                status_code=409,
                detail="Repository changed during review",
            )

        record = CodeReview(
            repository_id=repository_id,
            created_by=user_id,
            scope=payload.scope,
            status=result["status"],
            source_hash=before,
            engine_version=result["engine_version"],
            duration_ms=duration,
            scope_details={
                "paths": sorted(payload.paths),
                "source_count": len(sources),
                "mode": (
                    "hybrid"
                    if result["summary"].get("ai_status") in {"completed", "partial"}
                    else "static"
                ),
                "cloud_consent": payload.allow_cloud,
                **(
                    {
                        "baseline_origin": "client_supplied",
                        "baseline_hash": result["summary"]["baseline_hash"],
                    }
                    if payload.scope == "diff"
                    else {}
                ),
            },
            summary=result["summary"],
        )

        db.add(record)
        db.flush()

        for finding in result["findings"]:
            db.add(
                ReviewFinding(
                    review_id=record.id,
                    **finding,
                )
            )

        db.flush()

        old_ids = db.scalars(
            select(CodeReview.id)
            .where(CodeReview.repository_id == repository_id)
            .order_by(
                CodeReview.created_at.desc(),
                CodeReview.id.desc(),
            )
            .offset(MAX_HISTORY)
        ).all()

        if old_ids:
            db.execute(delete(CodeReview).where(CodeReview.id.in_(old_ids)))

        review_id = record.id

        db.commit()

        return get_review(
            db,
            workspace_id,
            repository_id,
            user_id,
            review_id,
        )

    except Exception:
        db.rollback()
        raise

    finally:
        REVIEW_SLOTS.release()


def review_source_hash(
    db,
    workspace_id,
    repository_id,
    user_id,
    payload,
):
    authorize(db, workspace_id, repository_id, user_id)

    if payload.scope == "diff":
        raise HTTPException(
            status_code=422,
            detail="Use repository or files scope",
        )

    sources = load_sources(db, repository_id, payload)

    return {
        "source_hash": source_snapshot(sources),
        "paths": sorted(sources),
        "source_count": len(sources),
    }
