"""Bounded subprocess execution for static analysis."""

import json
import os
import subprocess
import sys
from pathlib import Path

from backend.analysis.orchestrator import (
    ENGINE_VERSION,
    MAX_FILES,
    MAX_RESULT_BYTES,
    MAX_SOURCE_BYTES,
)

ROOT = Path(__file__).resolve().parents[2]
ANALYSIS_TIMEOUT_SECONDS = 60


def failed(message):
    return {
        "status": "failed",
        "engine_version": ENGINE_VERSION,
        "summary": {},
        "error": message,
    }


def run_isolated_analysis(
    sources: dict[str, str],
    timeout: float = ANALYSIS_TIMEOUT_SECONDS,
) -> dict:
    if len(sources) > MAX_FILES:
        return failed("Repository file limit exceeded")

    if (
        sum(len(source.encode("utf-8")) for source in sources.values())
        > MAX_SOURCE_BYTES
    ):
        return failed("Repository source limit exceeded")

    payload = json.dumps(
        sources,
        ensure_ascii=True,
        separators=(",", ":"),
    ).encode("utf-8")

    # Do not pass application API keys or database credentials.
    allowed = {
        "SYSTEMROOT",
        "WINDIR",
        "PATH",
        "TEMP",
        "TMP",
        "SYSTEMDRIVE",
        "LANG",
        "LC_ALL",
    }

    environment = {
        key: value for key, value in os.environ.items() if key.upper() in allowed
    }

    try:
        completed = subprocess.run(
            [
                sys.executable,
                "-E",
                "-s",
                "-m",
                "backend.analysis.worker",
            ],
            input=payload,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            cwd=ROOT,
            env=environment,
            timeout=timeout,
            check=False,
            shell=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )

    except subprocess.TimeoutExpired:
        return failed("Analysis execution timed out")

    except OSError:
        return failed("Analysis worker could not start")

    if completed.returncode != 0:
        return failed("Analysis worker stopped unexpectedly")

    if len(completed.stdout) > MAX_RESULT_BYTES:
        return failed("Analysis result limit exceeded")

    try:
        result = json.loads(completed.stdout)
    except (ValueError, UnicodeError):
        return failed("Invalid analysis worker response")

    if (
        not isinstance(result, dict)
        or result.get("status") not in {"completed", "partial", "unsupported", "failed"}
        or not isinstance(result.get("summary"), dict)
        or result.get("engine_version") != ENGINE_VERSION
    ):
        return failed("Invalid analysis worker response")

    return result
