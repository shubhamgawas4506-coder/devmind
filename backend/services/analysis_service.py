"""Authorized persistence and execution of repository analysis."""

from threading import BoundedSemaphore
from time import perf_counter
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import delete, select
from sqlalchemy.orm import Session, defer

from backend.analysis.isolated_runner import run_isolated_analysis
from backend.analysis.orchestrator import ENGINE_VERSION
from backend.models.analysis import RepositoryAnalysis
from backend.models.repository import RepositoryFile
from backend.security.rate_limit import RateLimiter
from backend.services.repository_service import require_repository
from backend.services.workspace_service import require_workspace

ANALYSIS_SLOTS = BoundedSemaphore(1)
analysis_limiter = RateLimiter()
MAX_HISTORY = 5
WRITERS = {"owner", "admin", "member"}


def list_analyses(db: Session, repository_id: UUID):
    return list(
        db.scalars(
            select(RepositoryAnalysis)
            .options(defer(RepositoryAnalysis.result))
            .where(RepositoryAnalysis.repository_id == repository_id)
            .order_by(
                RepositoryAnalysis.created_at.desc(),
                RepositoryAnalysis.id.desc(),
            )
            .limit(MAX_HISTORY)
        )
    )


def get_analysis(
    db: Session,
    repository_id: UUID,
    analysis_id: UUID | None = None,
):
    query = select(RepositoryAnalysis).where(
        RepositoryAnalysis.repository_id == repository_id
    )

    if analysis_id is not None:
        query = query.where(RepositoryAnalysis.id == analysis_id)

    query = query.order_by(
        RepositoryAnalysis.created_at.desc(),
        RepositoryAnalysis.id.desc(),
    ).limit(1)

    record = db.scalar(query)

    if record is None:
        raise HTTPException(
            status_code=404,
            detail="Analysis not found",
        )

    return record


def run_analysis(
    db: Session,
    workspace_id: UUID,
    repository_id: UUID,
    user_id: UUID,
):
    require_workspace(
        db,
        workspace_id,
        user_id,
        WRITERS,
    )

    require_repository(
        db,
        workspace_id,
        repository_id,
    )

    analysis_limiter.check(
        f"analysis:{user_id}",
        limit=3,
        window=60,
    )

    if not ANALYSIS_SLOTS.acquire(blocking=False):
        raise HTTPException(
            status_code=429,
            detail="Analysis capacity is busy",
            headers={"Retry-After": "10"},
        )

    try:
        rows = db.execute(
            select(
                RepositoryFile.path,
                RepositoryFile.content,
            )
            .where(RepositoryFile.repository_id == repository_id)
            .order_by(RepositoryFile.path)
            .limit(1501)
        ).all()

        sources = {path: content for path, content in rows}

        # Release the database transaction during CPU work.
        db.rollback()

        started = perf_counter()

        try:
            result = run_isolated_analysis(sources)

        except ValueError:
            result = {
                "status": "failed",
                "engine_version": ENGINE_VERSION,
                "summary": {},
                "error": "Analysis resource or input limit exceeded",
            }

        duration = int((perf_counter() - started) * 1000)

        # Recheck authorization after analysis.
        require_workspace(
            db,
            workspace_id,
            user_id,
            WRITERS,
            lock=True,
        )

        require_repository(
            db,
            workspace_id,
            repository_id,
        )

        record = RepositoryAnalysis(
            repository_id=repository_id,
            created_by=user_id,
            status=result["status"],
            engine_version=ENGINE_VERSION,
            duration_ms=duration,
            summary=result["summary"],
            result=result,
        )

        db.add(record)
        db.flush()

        old_ids = list(
            db.scalars(
                select(RepositoryAnalysis.id)
                .where(RepositoryAnalysis.repository_id == repository_id)
                .order_by(
                    RepositoryAnalysis.created_at.desc(),
                    RepositoryAnalysis.id.desc(),
                )
                .offset(MAX_HISTORY)
            )
        )

        if old_ids:
            db.execute(
                delete(RepositoryAnalysis).where(RepositoryAnalysis.id.in_(old_ids))
            )

        db.commit()
        db.refresh(record)

        return record

    finally:
        ANALYSIS_SLOTS.release()
