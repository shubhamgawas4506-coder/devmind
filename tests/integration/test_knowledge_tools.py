"""Documentation and private engineering memory integration."""

from uuid import uuid4

import pytest
from test_repositories import csrf, make_archive, upload

from backend.api.v1.knowledge_tools import limiter


@pytest.fixture(autouse=True)
def reset_knowledge_limiter():
    with limiter.lock:
        limiter.events.clear()
    yield
    with limiter.lock:
        limiter.events.clear()


@pytest.fixture
def knowledge_repository(accounts):
    owner, member, outsider, workspace = accounts
    archive = make_archive(
        {
            "main.py": 'def run():\n    """Run the engine."""\n    pass',
        }
    )
    response = upload(owner, workspace, archive)
    assert response.status_code == 201, response.text
    repository = response.json()["repository"]["id"]
    base = f"/api/v1/workspaces/{workspace}/repositories/{repository}"
    return owner, member, outsider, base


def payload():
    return {
        "category": "decision",
        "title": "Use static analysis",
        "content": "Do not execute imported code.",
    }


def test_documentation_endpoint(knowledge_repository):
    owner, _, _, base = knowledge_repository
    response = owner.get(base + "/documentation")
    assert response.status_code == 200
    data = response.json()
    assert data["summary"]["symbols"] == 1
    assert data["summary"]["coverage_percent"] == 100
    assert data["ai_calls"] == 0


def test_memory_crud(knowledge_repository):
    owner, _, _, base = knowledge_repository
    url = base + "/memory"
    response = owner.post(url, headers=csrf(owner), json=payload())
    assert response.status_code == 201, response.text
    memory_id = response.json()["id"]

    rows = owner.get(url).json()["memories"]
    assert len(rows) == 1
    assert rows[0]["id"] == memory_id

    updated = {**payload(), "title": "Updated decision"}
    response = owner.patch(f"{url}/{memory_id}", headers=csrf(owner), json=updated)
    assert response.status_code == 200
    assert response.json()["title"] == "Updated decision"

    response = owner.delete(f"{url}/{memory_id}", headers=csrf(owner))
    assert response.status_code == 204
    assert owner.get(url).json()["memories"] == []


def test_private_memory(knowledge_repository):
    owner, member, _, base = knowledge_repository
    url = base + "/memory"
    response = owner.post(url, headers=csrf(owner), json=payload())
    assert response.status_code == 201
    memory_id = response.json()["id"]

    assert member.get(url).json()["memories"] == []
    assert (
        member.patch(
            f"{url}/{memory_id}", headers=csrf(member), json=payload()
        ).status_code
        == 404
    )
    assert member.delete(f"{url}/{memory_id}", headers=csrf(member)).status_code == 404


def test_outsider_denied(knowledge_repository):
    _, _, outsider, base = knowledge_repository
    assert outsider.get(base + "/documentation").status_code == 404
    assert outsider.get(base + "/memory").status_code == 404


def test_memory_csrf(knowledge_repository):
    owner, _, _, base = knowledge_repository
    response = owner.post(base + "/memory", json=payload())
    assert response.status_code == 403


@pytest.mark.parametrize(
    "invalid",
    [
        {"category": "invalid"},
        {"title": ""},
        {"content": " "},
        {"content": "x" * 4001},
        {"unknown": True},
    ],
)
def test_memory_validation(knowledge_repository, invalid):
    owner, _, _, base = knowledge_repository
    response = owner.post(
        base + "/memory",
        headers=csrf(owner),
        json={**payload(), **invalid},
    )
    assert response.status_code == 422


def test_missing_memory(knowledge_repository):
    owner, _, _, base = knowledge_repository
    response = owner.delete(f"{base}/memory/{uuid4()}", headers=csrf(owner))
    assert response.status_code == 404
