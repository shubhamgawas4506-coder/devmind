"""Bound repository import bodies before multipart or JSON parsing."""

import re
from threading import BoundedSemaphore

from starlette.responses import JSONResponse

from backend.analysis.source_policy import MAX_ARCHIVE_BYTES

IMPORT_PATH = re.compile(
    r"^/api/v1/workspaces/[^/]+/repositories/import/(zip|github)/?$"
)

ZIP_BODY_LIMIT = MAX_ARCHIVE_BYTES + 1024 * 1024
GITHUB_BODY_LIMIT = 16 * 1024

# Single-process protection for a low-memory local installation.
IMPORT_SLOTS = BoundedSemaphore(1)


class RepositoryBodyLimitMiddleware:
    def __init__(self, app):
        self.app = app

    async def reject(self, scope, receive, send, status, message):
        response = JSONResponse(
            status_code=status,
            headers={
                "Cache-Control": "no-store",
                **({"Retry-After": "5"} if status == 429 else {}),
            },
            content={
                "error": {
                    "code": f"HTTP_{status}",
                    "message": message,
                }
            },
        )

        await response(scope, receive, send)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        match = IMPORT_PATH.fullmatch(scope.get("path", ""))

        if scope.get("method") != "POST" or not match:
            await self.app(scope, receive, send)
            return

        limit = ZIP_BODY_LIMIT if match.group(1) == "zip" else GITHUB_BODY_LIMIT

        lengths = [
            value
            for key, value in scope.get("headers", [])
            if key.lower() == b"content-length"
        ]

        if lengths:
            try:
                if len(lengths) != 1:
                    raise ValueError

                if not lengths[0].isdigit():
                    raise ValueError

                declared = int(lengths[0])

            except ValueError:
                await self.reject(scope, receive, send, 400, "Invalid Content-Length.")
                return

            if declared > limit:
                await self.reject(
                    scope, receive, send, 413, "Import request exceeds size limit."
                )
                return

        if not IMPORT_SLOTS.acquire(blocking=False):
            await self.reject(
                scope, receive, send, 429, "Another repository import is running."
            )
            return

        try:
            # Spool to disk instead of keeping an entire upload in RAM.
            from tempfile import SpooledTemporaryFile

            with SpooledTemporaryFile(
                max_size=256 * 1024,
                mode="w+b",
            ) as spool:
                total = 0

                while True:
                    message = await receive()

                    if message["type"] == "http.disconnect":
                        return

                    if message["type"] != "http.request":
                        continue

                    chunk = message.get("body", b"")
                    total += len(chunk)

                    if total > limit:
                        await self.reject(
                            scope,
                            receive,
                            send,
                            413,
                            "Import request exceeds size limit.",
                        )
                        return

                    spool.write(chunk)

                    if not message.get("more_body", False):
                        break

                spool.seek(0)
                remaining = total
                completed = False

                async def replay():
                    nonlocal remaining, completed

                    if completed:
                        return await receive()

                    chunk = spool.read(65536)
                    remaining -= len(chunk)
                    completed = remaining == 0

                    return {
                        "type": "http.request",
                        "body": chunk,
                        "more_body": not completed,
                    }

                await self.app(scope, replay, send)

        finally:
            IMPORT_SLOTS.release()
