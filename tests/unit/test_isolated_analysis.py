"""Analysis subprocess reliability tests."""

import json
import subprocess
from types import SimpleNamespace

from backend.analysis import isolated_runner as runner


def test_real_worker_analysis():
    source = chr(10).join(
        [
            "def greet():",
            "    return 1",
            "",
        ]
    )

    result = runner.run_isolated_analysis({"main.py": source})

    assert result["status"] == "completed", result
    assert result["summary"]["functions"] == 1


def test_real_worker_security_analysis():
    result = runner.run_isolated_analysis(
        {
            "main.py": "eval(input())",
        }
    )

    assert result["summary"]["security_findings"] >= 1


def test_worker_timeout(monkeypatch):
    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(args[0], 60)

    monkeypatch.setattr(runner.subprocess, "run", timeout)

    result = runner.run_isolated_analysis({"main.py": "pass"})

    assert result["status"] == "failed"
    assert "timed out" in result["error"]


def test_worker_start_failure(monkeypatch):
    def unavailable(*args, **kwargs):
        raise OSError("Unavailable")

    monkeypatch.setattr(runner.subprocess, "run", unavailable)

    result = runner.run_isolated_analysis({"main.py": "pass"})

    assert result["status"] == "failed"


def test_worker_crash(monkeypatch):
    monkeypatch.setattr(
        runner.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(
            returncode=1,
            stdout=b"",
        ),
    )

    result = runner.run_isolated_analysis({"main.py": "pass"})

    assert result["status"] == "failed"


def test_invalid_worker_json(monkeypatch):
    monkeypatch.setattr(
        runner.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(
            returncode=0,
            stdout=b"invalid",
        ),
    )

    assert runner.run_isolated_analysis({"main.py": "pass"})["status"] == "failed"


def test_invalid_worker_schema(monkeypatch):
    monkeypatch.setattr(
        runner.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(
            returncode=0,
            stdout=b"{}",
        ),
    )

    assert runner.run_isolated_analysis({"main.py": "pass"})["status"] == "failed"


def test_worker_result_limit(monkeypatch):
    monkeypatch.setattr(runner, "MAX_RESULT_BYTES", 10)

    monkeypatch.setattr(
        runner.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(
            returncode=0,
            stdout=b"x" * 11,
        ),
    )

    assert runner.run_isolated_analysis({"main.py": "pass"})["status"] == "failed"


def test_source_limit_before_worker_start(monkeypatch):
    monkeypatch.setattr(runner, "MAX_SOURCE_BYTES", 4)

    def unexpected(*args, **kwargs):
        raise AssertionError("Worker should not start")

    monkeypatch.setattr(runner.subprocess, "run", unexpected)

    assert runner.run_isolated_analysis({"main.py": "12345"})["status"] == "failed"


def test_file_limit_before_worker_start(monkeypatch):
    monkeypatch.setattr(runner, "MAX_FILES", 1)

    def unexpected(*args, **kwargs):
        raise AssertionError("Worker should not start")

    monkeypatch.setattr(runner.subprocess, "run", unexpected)

    result = runner.run_isolated_analysis(
        {
            "a.py": "pass",
            "b.py": "pass",
        }
    )

    assert result["status"] == "failed"


def test_worker_environment_excludes_credentials(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test-secret")
    monkeypatch.setenv("DATABASE_URL", "test-database")

    def inspect(*args, **kwargs):
        assert "GROQ_API_KEY" not in kwargs["env"]
        assert "DATABASE_URL" not in kwargs["env"]
        assert kwargs["shell"] is False
        assert kwargs["timeout"] == 60

        return SimpleNamespace(
            returncode=0,
            stdout=json.dumps(
                {
                    "status": "completed",
                    "summary": {},
                    "engine_version": runner.ENGINE_VERSION,
                }
            ).encode(),
        )

    monkeypatch.setattr(runner.subprocess, "run", inspect)

    assert runner.run_isolated_analysis({"main.py": "pass"})["status"] == "completed"


def test_large_repository():
    sources = {
        f"module_{index}.py": "def calculate(x): return x + 1" for index in range(500)
    }

    result = runner.run_isolated_analysis(sources)

    assert result["status"] == "completed"
    assert result["summary"]["analyzed_files"] == 500
    assert result["summary"]["functions"] == 500


def test_imported_source_is_not_executed(tmp_path):
    marker = tmp_path / "execution-marker.txt"

    source = chr(10).join(
        [
            "from pathlib import Path",
            f"Path({str(marker)!r}).write_text('executed')",
            "",
        ]
    )

    result = runner.run_isolated_analysis({"main.py": source})

    assert result["status"] == "completed", result
    assert result["summary"]["analyzed_files"] == 1
    assert not marker.exists()
