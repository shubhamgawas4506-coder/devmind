"""Bounded persistent operational history."""

import sqlite3
from contextlib import closing
from time import time


def record_snapshot(path, snapshot, now=None):
    now = time() if now is None else now
    hour = int(now // 3600) * 3600
    metrics = snapshot["metrics"]

    with closing(sqlite3.connect(path, timeout=2)) as db:
        with db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS monitoring_history (
                    hour INTEGER PRIMARY KEY,
                    sampled_at REAL NOT NULL,
                    requests INTEGER NOT NULL,
                    average_ms REAL,
                    p95_ms REAL,
                    error_rate REAL,
                    available_ram_mb REAL,
                    database_status TEXT NOT NULL
                )
            """)

            db.execute("""
                CREATE TABLE IF NOT EXISTS monitoring_incidents (
                    hour INTEGER NOT NULL,
                    message TEXT NOT NULL,
                    first_seen REAL NOT NULL,
                    last_seen REAL NOT NULL,
                    observations INTEGER NOT NULL DEFAULT 1,
                    PRIMARY KEY (hour, message)
                )
            """)

            db.execute(
                """
                INSERT INTO monitoring_history
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(hour) DO UPDATE SET
                    sampled_at = excluded.sampled_at,
                    requests = excluded.requests,
                    average_ms = excluded.average_ms,
                    p95_ms = excluded.p95_ms,
                    error_rate = excluded.error_rate,
                    available_ram_mb = excluded.available_ram_mb,
                    database_status = excluded.database_status
            """,
                (
                    hour,
                    now,
                    metrics["window_requests"],
                    metrics["average_ms"],
                    metrics["p95_ms"],
                    metrics["error_rate"],
                    snapshot["available_ram_mb"],
                    snapshot["database"]["status"],
                ),
            )

            for warning in snapshot["warnings"]:
                db.execute(
                    """
                    INSERT INTO monitoring_incidents
                    VALUES (?, ?, ?, ?, 1)
                    ON CONFLICT(hour, message) DO UPDATE SET
                        last_seen = excluded.last_seen,
                        observations = observations + 1
                """,
                    (hour, warning, now, now),
                )

            cutoff = hour - 30 * 86400

            for table in (
                "monitoring_history",
                "monitoring_incidents",
            ):
                db.execute(
                    f"DELETE FROM {table} WHERE hour < ?",
                    (cutoff,),
                )

        db.row_factory = sqlite3.Row

        history = db.execute("""
            SELECT * FROM monitoring_history
            ORDER BY hour DESC LIMIT 720
        """).fetchall()

        incidents = db.execute("""
            SELECT * FROM monitoring_incidents
            ORDER BY last_seen DESC LIMIT 50
        """).fetchall()

    return {
        "status": "available",
        "retention_days": 30,
        "history": [dict(row) for row in reversed(history)],
        "incidents": [dict(row) for row in incidents],
    }
