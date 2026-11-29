from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select
from test_repositories import base, csrf, upload

from backend.database.session import get_session_factory
from backend.models.knowledge import (
    RepositoryKnowledgeChunk,
    RepositoryKnowledgeIndex,
)


@pytest.fixture
def indexed(accounts):
    owner, member, outsider, workspace = accounts

    response = upload(owner, workspace)

    assert response.status_code == 201

    repository_id = response.json()["repository"]["id"]

    url = base(workspace) + "/" + repository_id + "/knowledge"

    return owner, member, outsider, url, repository_id


def test_automatic_index(indexed):
    owner, _, _, url, _ = indexed

    response = owner.get(url)

    assert response.status_code == 200
    assert response.json()["status"] == "ready"
    assert response.json()["chunk_count"] == 2


def test_index_persisted(indexed):
    _, _, _, _, repository_id = indexed

    with get_session_factory(testing=True)() as db:
        record = db.get(
            RepositoryKnowledgeIndex,
            UUID(repository_id),
        )

        assert record is not None
        assert record.chunk_count == 2

        chunks = db.scalars(
            select(RepositoryKnowledgeChunk).where(
                RepositoryKnowledgeChunk.repository_id == UUID(repository_id)
            )
        ).all()

        assert len(chunks) == 2
        assert all(c.start_line >= 1 for c in chunks)
        assert all(c.end_line >= c.start_line for c in chunks)
        assert all(c.path != ".env" for c in chunks)


def test_rebuild_idempotent(indexed):
    owner, _, _, url, _ = indexed

    first = owner.get(url).json()

    response = owner.post(
        url + "/rebuild",
        headers=csrf(owner),
    )

    assert response.status_code == 200

    second = response.json()

    assert first["source_hash"] == second["source_hash"]
    assert first["chunk_count"] == second["chunk_count"]


def test_member_read(indexed):
    _, member, _, url, _ = indexed
    assert member.get(url).status_code == 200


def test_outsider_denied(indexed):
    _, _, outsider, url, _ = indexed

    assert outsider.get(url).status_code == 404

    assert (
        outsider.post(
            url + "/rebuild",
            headers=csrf(outsider),
        ).status_code
        == 404
    )


def test_rebuild_requires_csrf(indexed):
    owner, _, _, url, _ = indexed
    assert owner.post(url + "/rebuild").status_code == 403


def test_unauthenticated(client):
    url = base(uuid4()) + "/" + str(uuid4()) + "/knowledge"

    assert client.get(url).status_code == 401


def test_repository_delete_cascade(indexed):
    owner, _, _, url, repository_id = indexed

    response = owner.delete(
        url.removesuffix("/knowledge"),
        headers=csrf(owner),
    )

    assert response.status_code == 200

    with get_session_factory(testing=True)() as db:
        assert (
            db.get(
                RepositoryKnowledgeIndex,
                UUID(repository_id),
            )
            is None
        )

        count = db.scalar(
            select(func.count())
            .select_from(RepositoryKnowledgeChunk)
            .where(RepositoryKnowledgeChunk.repository_id == UUID(repository_id))
        )

        assert count == 0
