from datetime import UTC, datetime
from time import monotonic

from backend.ai.providers.registry import public_provider_statuses
from backend.core.config import settings

START_TIME = monotonic()


def get_health() -> dict:
    return {
        "status": "healthy",
        "application": settings.app_name,
        "version": settings.app_version,
        "environment": settings.app_env,
        "timestamp": datetime.now(UTC).isoformat(),
        "uptime_seconds": round(monotonic() - START_TIME, 2),
    }


def get_provider_configuration() -> dict:
    providers = public_provider_statuses(settings)

    providers.append(
        {
            "id": "static",
            "name": "Static Analysis",
            "type": "deterministic",
            "configured": True,
            "enabled": True,
            "model": None,
            "status": "available",
            "capability": "static_analysis",
        }
    )

    return {
        "preferred_provider": settings.ai_provider,
        "providers": providers,
    }
