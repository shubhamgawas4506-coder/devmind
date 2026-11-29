import json
import logging
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler

from backend.core.config import settings


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }

        for key in (
            "request_id",
            "method",
            "status_code",
            "duration_ms",
        ):
            if hasattr(record, key):
                payload[key] = getattr(record, key)

        return json.dumps(payload, ensure_ascii=False)


def configure_logging() -> None:
    settings.logs_dir.mkdir(parents=True, exist_ok=True)

    logger = logging.getLogger("devmind")
    logger.setLevel(logging.DEBUG if settings.debug else logging.INFO)
    logger.propagate = False

    if logger.handlers:
        return

    formatter = JsonFormatter()

    console = logging.StreamHandler()
    console.setFormatter(formatter)

    file_handler = RotatingFileHandler(
        settings.logs_dir / "devmind.log",
        maxBytes=2_000_000,
        backupCount=3,
        encoding="utf-8",
    )

    file_handler.setFormatter(formatter)

    logger.addHandler(console)
    logger.addHandler(file_handler)


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(f"devmind.{name}")
