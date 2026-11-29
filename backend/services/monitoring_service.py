"""Read-only operational health checks."""

import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from time import perf_counter

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from backend.ai.providers.local_resources import available_ram_mb
from backend.core.config import settings
from backend.core.telemetry import telemetry
from backend.services.lite_service import DAILY_LIMIT, MINUTE_LIMIT


def usage_snapshot(path, now=None):
    now = now or datetime.now(UTC)

    start = now.replace(hour=0, minute=0, second=0, microsecond=0)

    result = {
        "daily_limit": DAILY_LIMIT,
        "minute_limit": MINUTE_LIMIT,
        "daily_used": None,
        "daily_remaining": None,
        "minute_used": None,
        "reset_at": (start + timedelta(days=1)).isoformat(),
        "scope": "shared engineering AI allowance",
        "status": "unavailable",
    }

    if not path.exists():
        result.update(
            daily_used=0,
            daily_remaining=DAILY_LIMIT,
            minute_used=0,
            status="not_initialized",
        )
        return result

    try:
        with closing(
            sqlite3.connect(
                path.resolve().as_uri() + "?mode=ro",
                uri=True,
                timeout=1,
            )
        ) as connection:
            daily = connection.execute(
                "SELECT COUNT(*) FROM lite_usage WHERE created_at >= ?",
                (start.timestamp(),),
            ).fetchone()[0]

            minute = connection.execute(
                "SELECT COUNT(*) FROM lite_usage WHERE created_at > ?",
                (now.timestamp() - 60,),
            ).fetchone()[0]

        result.update(
            daily_used=daily,
            daily_remaining=max(0, DAILY_LIMIT - daily),
            minute_used=minute,
            status="available",
        )
    except (sqlite3.Error, OSError):
        pass

    return result


def database_snapshot(db):
    started = perf_counter()

    try:
        db.execute(text("SELECT 1")).scalar_one()

        return {
            "status": "reachable",
            "latency_ms": round((perf_counter() - started) * 1000, 2),
        }
    except SQLAlchemyError:
        db.rollback()

        return {
            "status": "unavailable",
            "latency_ms": None,
        }


def monitoring_snapshot(db):
    metrics = telemetry.snapshot()
    database = database_snapshot(db)
    memory = available_ram_mb()
    usage = usage_snapshot(settings.storage_dir / "lite_usage.sqlite3")

    warnings = []

    if database["status"] != "reachable":
        warnings.append("PostgreSQL connectivity check failed.")

    if memory is not None and memory < 500:
        warnings.append("Available system RAM is below 500 MB.")

    if (
        metrics["window_requests"] >= 10
        and metrics["error_rate"] is not None
        and metrics["error_rate"] >= 5
    ):
        warnings.append("Server error rate is at least 5% in the retained sample.")

    if metrics["p95_ms"] is not None and metrics["p95_ms"] > 2000:
        warnings.append("P95 API response time exceeds 2 seconds.")

    if usage["daily_remaining"] == 0:
        warnings.append("Shared daily AI allowance exhausted.")

    if metrics["sample_truncated"]:
        warnings.append(
            "Traffic exceeded sample capacity. "
            "Window metrics represent retained requests only."
        )

    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "scope": "current DevMind server process",
        "backend": "online",
        "database": database,
        "available_ram_mb": memory,
        "ai_usage": usage,
        "metrics": metrics,
        "warnings": warnings,
        "ai_calls": 0,
    }
