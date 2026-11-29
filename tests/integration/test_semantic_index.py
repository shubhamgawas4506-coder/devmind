from types import SimpleNamespace
from uuid import UUID

import pytest
from sqlalchemy import select
from test_repositories import upload

from backend.ai.providers.contracts import ProviderError
from backend.database.session import get_session_factory
from backend.models.knowledge import RepositoryKnowledgeChunk
from backend.services import semantic_service as service


@pytest.fixture
def semantic_repository(accounts):
    owner, _, _, workspace = accounts

    response = upload(owner, workspace)

    assert response.status_code == 201

    return UUID(response.json()["repository"]["id"])


@pytest.fixture
def fake_model(monkeypatch):
    monkeypatch.setattr(
        service,
        "current_key",
        lambda config: "a" * 64,
    )

    def embed(request, config):
        return SimpleNamespace(
            dimensions=384,
            vectors=[[1.0] + [0.0] * 383 for _ in request.texts],
            duration_ms=1,
        )

    monkeypatch.setattr(service, "embed_local", embed)


def test_embedding_persistence(semantic_repository, fake_model):
    with get_session_factory(testing=True)() as db:
        result = service.build_batch(db, semantic_repository)

        assert result["processed"] == 2
        assert result["remaining"] == 0

    with get_session_factory(testing=True)() as db:
        chunks = db.scalars(
            select(RepositoryKnowledgeChunk).where(
                RepositoryKnowledgeChunk.repository_id == semantic_repository
            )
        ).all()

        assert len(chunks) == 2
        assert all(len(chunk.embedding) == 1536 for chunk in chunks)


def test_resumable_idempotent_index(semantic_repository, fake_model):
    with get_session_factory(testing=True)() as db:
        service.build_batch(db, semantic_repository)

        second = service.build_batch(db, semantic_repository)

        assert second["processed"] == 0
        assert second["remaining"] == 0


def test_model_change_reindexes(semantic_repository, fake_model, monkeypatch):
    with get_session_factory(testing=True)() as db:
        service.build_batch(db, semantic_repository)

        monkeypatch.setattr(
            service,
            "current_key",
            lambda config: "b" * 64,
        )

        second = service.build_batch(db, semantic_repository)

        assert second["processed"] == 2


def test_memory_failure_preserves_index(semantic_repository, fake_model, monkeypatch):
    def unavailable(*args, **kwargs):
        raise ProviderError(
            "huggingface",
            "insufficient_memory",
            True,
        )

    monkeypatch.setattr(service, "embed_local", unavailable)

    with get_session_factory(testing=True)() as db:
        with pytest.raises(ProviderError):
            service.build_batch(db, semantic_repository)

        status = service.semantic_status(
            db,
            semantic_repository,
            "a" * 64,
        )

        assert status["embedded"] == 0
        assert status["total"] == 2
