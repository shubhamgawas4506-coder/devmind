from types import SimpleNamespace
from uuid import UUID

import pytest
from test_repositories import base, csrf, make_archive, upload

from backend.ai.providers.contracts import ProviderError
from backend.database.session import get_session_factory
from backend.services import semantic_service


@pytest.fixture
def indexed_repository(accounts):
    owner, member, outsider, workspace = accounts

    archive = make_archive(
        {
            "auth.py": ("def validate_token(token):\n    return bool(token)\n"),
            "dashboard.py": ("def render_dashboard():\n    return 'dashboard'\n"),
        }
    )

    response = upload(owner, workspace, data=archive)
    assert response.status_code == 201

    repository_id = response.json()["repository"]["id"]
    url = base(workspace) + "/" + repository_id + "/lite/ask"

    return owner, member, outsider, UUID(repository_id), url


def ask(client, url, question="validate_token"):
    return client.post(
        url,
        headers=csrf(client),
        json={"question": question, "allow_cloud": False},
    )


@pytest.fixture
def local_model(monkeypatch):
    monkeypatch.setattr(
        semantic_service,
        "current_key",
        lambda config: "a" * 64,
    )

    def embed(request, config):
        vectors = []

        for text in request.texts:
            vector = [0.0] * 384

            if "dashboard" in text.lower():
                vector[1] = 1.0
            elif "unknown" in text.lower():
                vector[2] = 1.0
            else:
                vector[0] = 1.0

            vectors.append(vector)

        return SimpleNamespace(
            dimensions=384,
            vectors=vectors,
            duration_ms=1,
        )

    monkeypatch.setattr(semantic_service, "embed_local", embed)


def prepare(repository_id):
    with get_session_factory(testing=True)() as db:
        result = semantic_service.build_batch(db, repository_id)

    assert result["remaining"] == 0


def test_hybrid_lite(indexed_repository, local_model):
    owner, _, _, repository_id, url = indexed_repository

    prepare(repository_id)

    response = ask(owner, url)

    assert response.status_code == 200

    body = response.json()

    assert body["retrieval"] == "hybrid_rrf"
    assert body["semantic_used"] is True
    assert body["api_calls"] == 0
    assert body["sources"][0]["path"] == "auth.py"


def test_no_embeddings_fallback(indexed_repository, local_model):
    owner, _, _, _, url = indexed_repository

    body = ask(owner, url).json()

    assert body["retrieval"] == "persistent_bm25"
    assert body["semantic_status"] == "not_embedded"


def test_memory_fallback(indexed_repository, local_model, monkeypatch):
    owner, _, _, repository_id, url = indexed_repository

    prepare(repository_id)

    def unavailable(*args, **kwargs):
        raise ProviderError("huggingface", "insufficient_memory", True)

    monkeypatch.setattr(semantic_service, "embed_local", unavailable)

    response = ask(owner, url)

    assert response.status_code == 200

    body = response.json()

    assert body["retrieval"] == "persistent_bm25"
    assert body["semantic_status"] == "unavailable"
    assert body["semantic_reason"] == "insufficient_memory"
    assert body["semantic_diagnostics"]["fallback"] == "keyword"
    assert body["semantic_diagnostics"]["cloud_used"] is False
    assert body["sources"][0]["path"] == "auth.py"


def test_hybrid_outsider(indexed_repository, local_model):
    _, _, outsider, repository_id, url = indexed_repository

    prepare(repository_id)

    assert ask(outsider, url).status_code == 404


def test_hybrid_member(indexed_repository, local_model):
    _, member, _, repository_id, url = indexed_repository

    prepare(repository_id)

    response = ask(member, url)

    assert response.status_code == 200
    assert response.json()["retrieval"] == "hybrid_rrf"


def test_unknown_question(indexed_repository, local_model):
    owner, _, _, repository_id, url = indexed_repository

    prepare(repository_id)

    response = ask(owner, url, "zzzxxyyunknown")

    assert response.status_code == 200
    assert response.json()["sources"] == []


def test_targeted_error_question_retrieves_code(indexed_repository, local_model):
    owner, _, _, _, url = indexed_repository

    response = ask(owner, url, "Explain validate_token error")

    assert response.status_code == 200

    body = response.json()

    assert body["reasoning_intent"] == "debugging"
    assert body["sources"]
    assert body["sources"][0]["path"] == "auth.py"
    assert body["api_calls"] == 0


def test_targeted_security_question_retrieves_code(indexed_repository, local_model):
    owner, _, _, _, url = indexed_repository

    response = ask(owner, url, "Explain validate_token security")

    assert response.status_code == 200

    body = response.json()

    assert body["reasoning_intent"] == "security"
    assert body["sources"]
    assert body["sources"][0]["path"] == "auth.py"
    assert body["api_calls"] == 0


def test_explicit_audit_still_available(indexed_repository, local_model):
    owner, _, _, _, url = indexed_repository

    response = ask(owner, url, "Security audit")

    assert response.status_code == 200
    assert response.json()["api_calls"] == 0
    assert response.json()["sources"] == []


def test_missing_explicit_identifier_skips_semantic(
    indexed_repository,
    local_model,
    monkeypatch,
):
    owner, _, _, repository_id, url = indexed_repository

    prepare(repository_id)

    def forbidden(*args, **kwargs):
        pytest.fail("Semantic inference should have been skipped")

    monkeypatch.setattr(
        semantic_service,
        "embed_local",
        forbidden,
    )

    response = ask(owner, url, "UnknownNonexistentSymbolXYZ")

    assert response.status_code == 200

    body = response.json()

    assert body["sources"] == []
    assert body["semantic_status"] == "skipped"
    assert body["semantic_used"] is False
    assert body["api_calls"] == 0


def test_existing_explicit_identifier_still_uses_semantic(
    indexed_repository,
    local_model,
):
    owner, _, _, repository_id, url = indexed_repository

    prepare(repository_id)

    body = ask(owner, url, "validate_token").json()

    assert body["semantic_used"] is True
    assert body["retrieval"] == "hybrid_rrf"


@pytest.fixture
def isolated_repositories(accounts, local_model):
    owner, _, _, workspace = accounts

    repositories = []

    for symbol in (
        "alpha_private_token",
        "beta_private_token",
    ):
        archive = make_archive(
            {
                "shared.py": ("def " + symbol + "():\n    return '" + symbol + "'\n"),
            }
        )

        response = upload(
            owner,
            workspace,
            data=archive,
        )

        assert response.status_code == 201

        repository_id = response.json()["repository"]["id"]

        prepare(UUID(repository_id))

        url = base(workspace) + "/" + repository_id + "/lite/ask"

        repositories.append(url)

    return owner, repositories


@pytest.mark.parametrize(
    "position,own_symbol,foreign_symbol",
    [
        (0, "alpha_private_token", "beta_private_token"),
        (1, "beta_private_token", "alpha_private_token"),
    ],
)
def test_repository_evidence_isolation(
    isolated_repositories,
    position,
    own_symbol,
    foreign_symbol,
):
    owner, urls = isolated_repositories

    response = ask(owner, urls[position], own_symbol)

    assert response.status_code == 200

    body = response.json()

    assert body["sources"]
    assert body["api_calls"] == 0
    assert body["citation_rejected"] == 0
    assert body["sources"][0]["symbol"] == own_symbol
    assert body["sources"][0]["source_verified"] is True

    assert foreign_symbol not in str(body)

    foreign = ask(
        owner,
        urls[position],
        foreign_symbol,
    )

    assert foreign.status_code == 200
    assert foreign.json()["sources"] == []
    assert foreign.json()["citations"] == []
    assert foreign.json()["api_calls"] == 0


def test_identical_paths_have_distinct_fingerprints(
    isolated_repositories,
):
    owner, urls = isolated_repositories

    first = ask(owner, urls[0], "alpha_private_token").json()

    second = ask(owner, urls[1], "beta_private_token").json()

    left = first["sources"][0]
    right = second["sources"][0]

    assert left["path"] == right["path"]
    assert left["source_fingerprint"] != right["source_fingerprint"]


def test_repository_isolation_during_keyword_fallback(
    isolated_repositories,
    monkeypatch,
):
    owner, urls = isolated_repositories

    def unavailable(*args, **kwargs):
        raise ProviderError(
            "huggingface",
            "insufficient_memory",
            True,
        )

    monkeypatch.setattr(
        semantic_service,
        "embed_local",
        unavailable,
    )

    for url, symbol in zip(
        urls,
        ("alpha_private_token", "beta_private_token"),
        strict=True,
    ):
        response = ask(owner, url, symbol)

        assert response.status_code == 200

        body = response.json()

        assert body["retrieval"] == "persistent_bm25"
        assert body["semantic_used"] is False
        assert body["sources"][0]["symbol"] == symbol
        assert body["sources"][0]["source_verified"] is True
        assert body["api_calls"] == 0
