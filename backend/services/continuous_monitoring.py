"""Periodic operational sampling independent of browser activity."""

import asyncio

from backend.core.config import settings
from backend.core.logging import get_logger
from backend.database.session import get_session_factory
from backend.services.monitoring_history import record_snapshot
from backend.services.monitoring_service import monitoring_snapshot

logger = get_logger("monitoring")


def sample():
    factory = get_session_factory(testing=False)
    with factory() as db:
        snapshot = monitoring_snapshot(db)
        record_snapshot(
            settings.storage_dir / "monitoring_history.sqlite3",
            snapshot,
        )


async def monitor():
    while True:
        try:
            await asyncio.to_thread(sample)
        except Exception as exc:
            logger.warning(
                "Operational sampling failed: %s",
                type(exc).__name__,
            )
        await asyncio.sleep(300)
