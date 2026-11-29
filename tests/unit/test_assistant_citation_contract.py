from hashlib import sha256
from unittest.mock import MagicMock
from uuid import uuid4

from backend.services.assistant_cloud_service import (
    verified_cloud_sources,
)


def test_real_citation_verification_contract(monkeypatch):
    content = "def calculate(value):\n    return value + 1"
    fingerprint = sha256(content.encode("utf-8")).hexdigest()

    source = {
        "path": "calculator.py",
        "start_line": 1,
        "end_line": 2,
        "excerpt": content,
        "citation_id": "S1",
    }

    citation = {
        "id": "S1",
        "path": "calculator.py",
        "start_line": 1,
        "end_line": 2,
        "source_verified": True,
        "source_fingerprint": fingerprint,
    }

    db = MagicMock()
    db.execute.return_value.all.return_value = [("calculator.py", content)]

    local = {
        "sources": [source],
        "citations": [citation],
    }

    sources, excluded = verified_cloud_sources(db, uuid4(), local)

    assert len(sources) == 1
    assert sources[0]["citation_id"] == "S1"
    assert sources[0]["excerpt"] == content
    assert excluded == 0

    source["excerpt"] = "incorrect source content"

    sources, excluded = verified_cloud_sources(db, uuid4(), local)

    assert sources == []
    assert excluded == 1
