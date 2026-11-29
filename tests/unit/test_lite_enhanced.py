import pytest
from pydantic import ValidationError

from backend.services.lite_service import (
    LiteQuestion,
    build_prompt,
    enhance,
    reserve_credit,
)


def test_local_default():
    result = enhance(LiteQuestion(question="What is Python?"))
    assert result["mode"] == "local"
    assert result["api_calls"] == 0


def test_local_repository_preserved():
    local = {
        "answer": "Repository evidence",
        "sources": [],
        "mode": "local",
        "api_calls": 0,
    }

    assert enhance(LiteQuestion(question="Explain code"), local) == local


def test_strict_cloud_consent():
    with pytest.raises(ValidationError):
        LiteQuestion(question="Hello", allow_cloud="true")


def test_minute_limit(tmp_path):
    path = tmp_path / "usage.sqlite3"

    assert reserve_credit(path, 10000)[0]
    assert reserve_credit(path, 10001)[0]
    assert reserve_credit(path, 10002)[1] == "minute_limit"
    assert reserve_credit(path, 10061)[0]


def test_daily_limit_persists(tmp_path):
    path = tmp_path / "usage.sqlite3"

    for i in range(15):
        assert reserve_credit(path, 10000 + i * 61)[0]

    assert reserve_credit(path, 12000)[1] == "daily_limit"


def test_daily_reset(tmp_path):
    path = tmp_path / "usage.sqlite3"

    for i in range(15):
        assert reserve_credit(path, 10000 + i * 61)[0]

    assert reserve_credit(path, 90000)[0]


def test_context_limit():
    payload = LiteQuestion(
        question="Explain this repository",
        history=[{"role": "user", "content": "x" * 1000} for _ in range(6)],
    )

    evidence = {
        "answer": "a" * 2000,
        "sources": [{"excerpt": "b" * 1000} for _ in range(5)],
    }

    assert len(build_prompt(payload, evidence).encode("utf-8")) <= 9000


def test_history_limit():
    with pytest.raises(ValidationError):
        LiteQuestion(
            question="Hello",
            history=[{"role": "user", "content": "Hello"} for _ in range(7)],
        )
