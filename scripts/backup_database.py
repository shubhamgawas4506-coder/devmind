"""Create and inspect a PostgreSQL custom-format backup."""

import hashlib
import json
import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path

from backend.core.config import settings
from backend.database.session import validate_database_url


def main():
    url = validate_database_url(
        settings.database_url.get_secret_value(),
        testing=False,
    )

    tools = Path("C:/Program Files/PostgreSQL/15/bin")
    destination = Path("D:/DevMindV1_Backups/database")
    destination.mkdir(parents=True, exist_ok=True)

    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    archive = destination / f"devmind-{stamp}.dump"
    partial = archive.with_suffix(".partial")

    env = os.environ.copy()
    env["PGPASSWORD"] = url.password or ""
    env["PGCONNECT_TIMEOUT"] = "10"

    try:
        subprocess.run(
            [
                str(tools / "pg_dump.exe"),
                "--host",
                url.host or "localhost",
                "--port",
                str(url.port or 5432),
                "--username",
                url.username,
                "--dbname",
                url.database,
                "--format=custom",
                "--no-owner",
                "--no-privileges",
                "--no-password",
                "--file",
                str(partial),
            ],
            env=env,
            check=True,
            timeout=300,
        )

        listing = subprocess.run(
            [str(tools / "pg_restore.exe"), "--list", str(partial)],
            capture_output=True,
            check=True,
            timeout=60,
        )

        if b"TABLE DATA" not in listing.stdout:
            raise RuntimeError("Backup contains no table data entries")

        partial.replace(archive)

        with archive.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()

        manifest = {
            "database": url.database,
            "created_at": stamp,
            "bytes": archive.stat().st_size,
            "sha256": digest,
            "archive_structure_verified": True,
            "restore_verified": False,
        }

        archive.with_suffix(".json").write_text(
            json.dumps(manifest, indent=2),
            encoding="utf-8",
        )

        print("Database backup:", archive)
        print("SHA256:", digest)
        print("Archive structure: VERIFIED")
        print("Actual restore: NOT YET VERIFIED")
    finally:
        partial.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
