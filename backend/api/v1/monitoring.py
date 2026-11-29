import sqlite3

from fastapi import APIRouter, Depends, HTTPException

from backend.core.config import settings
from backend.security.dependencies import Database, require_auth
from backend.services.monitoring_history import record_snapshot
from backend.services.monitoring_service import monitoring_snapshot

router = APIRouter(tags=["Monitoring"])


@router.get("/monitoring")
def monitoring(db: Database, auth=Depends(require_auth)):
    user, _ = auth

    # Workspace ownership is not global operator authorization.
    # Use an explicitly configured account ID.
    if (
        not settings.monitoring_operator_id
        or str(user.id) != settings.monitoring_operator_id
    ):
        raise HTTPException(403, "Operator access required")

    result = monitoring_snapshot(db)

    try:
        result["persistent"] = record_snapshot(
            settings.storage_dir / "monitoring_history.sqlite3",
            result,
        )
    except (sqlite3.Error, OSError):
        result["persistent"] = {
            "status": "unavailable",
            "history": [],
            "incidents": [],
        }

    return result
