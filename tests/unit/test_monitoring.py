from datetime import UTC, datetime

from backend.core.telemetry import Telemetry
from backend.services.lite_service import reserve_credit
from backend.services.monitoring_service import usage_snapshot


def test_empty_metrics():
    result = Telemetry().snapshot()
    assert result["total_requests"] == 0
    assert result["average_ms"] is None
    assert result["error_rate"] is None


def test_measured_latency():
    telemetry = Telemetry()
    telemetry.record("GET", "/api/test", 200, 100)
    telemetry.record("GET", "/api/test", 200, 300)
    result = telemetry.snapshot()
    assert result["average_ms"] == 200
    assert result["p95_ms"] == 300


def test_error_classification():
    telemetry = Telemetry()
    telemetry.record("GET", "/api/test", 200, 10)
    telemetry.record("GET", "/api/test", 404, 20)
    telemetry.record("POST", "/api/test", 500, 30)
    result = telemetry.snapshot()
    assert result["window_client_errors"] == 1
    assert result["window_server_errors"] == 1
    assert result["error_rate"] == 33.33


def test_bounded_storage():
    telemetry = Telemetry(capacity=3)

    for _ in range(10):
        telemetry.record("GET", "/api/test", 200, 10)

    result = telemetry.snapshot()
    assert result["total_requests"] == 10
    assert result["window_requests"] == 3
    assert result["sample_truncated"] is True


def test_slow_endpoints():
    telemetry = Telemetry()
    telemetry.record("GET", "/api/fast", 200, 10)
    telemetry.record("GET", "/api/slow", 200, 900)
    assert telemetry.snapshot()["slow_endpoints"][0]["endpoint"] == "GET /api/slow"


def test_usage_missing_database(tmp_path):
    path = tmp_path / "missing.sqlite3"
    result = usage_snapshot(path)
    assert result["daily_remaining"] == 15
    assert not path.exists()


def test_usage_read_does_not_consume_credit(tmp_path):
    path = tmp_path / "usage.sqlite3"
    now = datetime.now(UTC)
    reserve_credit(path, now.timestamp())

    first = usage_snapshot(path, now)
    second = usage_snapshot(path, now)

    assert first == second
    assert first["daily_used"] == 1
    assert first["daily_remaining"] == 14
