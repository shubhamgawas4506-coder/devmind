from backend.services.monitoring_history import record_snapshot


def sample():
    return {
        "metrics": {
            "window_requests": 20,
            "average_ms": 50,
            "p95_ms": 100,
            "error_rate": 5,
        },
        "available_ram_mb": 700,
        "database": {"status": "reachable"},
        "warnings": ["Test reliability warning"],
    }


def test_history_persists(tmp_path):
    path = tmp_path / "monitoring.sqlite3"

    record_snapshot(path, sample(), now=3600)
    result = record_snapshot(path, sample(), now=7200)

    assert len(result["history"]) == 2
    assert len(result["incidents"]) == 2


def test_hourly_deduplication(tmp_path):
    path = tmp_path / "monitoring.sqlite3"

    record_snapshot(path, sample(), now=3600)
    result = record_snapshot(path, sample(), now=3615)

    assert len(result["history"]) == 1
    assert result["incidents"][0]["observations"] == 2


def test_retention(tmp_path):
    path = tmp_path / "monitoring.sqlite3"

    record_snapshot(path, sample(), now=3600)

    result = record_snapshot(path, sample(), now=3600 + 31 * 86400)

    assert len(result["history"]) == 1
    assert len(result["incidents"]) == 1


def test_no_incidents_without_warnings(tmp_path):
    data = sample()
    data["warnings"] = []

    result = record_snapshot(tmp_path / "monitoring.sqlite3", data)

    assert result["incidents"] == []
