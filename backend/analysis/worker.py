"""Short-lived static analysis subprocess."""

import json
import sys

from backend.analysis.orchestrator import (
    ENGINE_VERSION,
    MAX_SOURCE_BYTES,
    analyze_repository,
)

MAX_INPUT_BYTES = 64 * 1024 * 1024


def main():
    try:
        raw = sys.stdin.buffer.read(MAX_INPUT_BYTES + 1)

        if len(raw) > MAX_INPUT_BYTES:
            raise ValueError("Input limit exceeded")

        sources = json.loads(raw)

        if not isinstance(sources, dict):
            raise ValueError("Invalid input")

        if not all(
            isinstance(path, str) and isinstance(source, str)
            for path, source in sources.items()
        ):
            raise ValueError("Invalid source mapping")

        if (
            sum(len(source.encode("utf-8")) for source in sources.values())
            > MAX_SOURCE_BYTES
        ):
            raise ValueError("Source limit exceeded")

        result = analyze_repository(sources)

    except ValueError:
        result = {
            "status": "failed",
            "engine_version": ENGINE_VERSION,
            "summary": {},
            "error": "Analysis resource or input limit exceeded",
        }

    sys.stdout.buffer.write(
        json.dumps(
            result,
            ensure_ascii=True,
            separators=(",", ":"),
        ).encode("utf-8")
    )


if __name__ == "__main__":
    main()
