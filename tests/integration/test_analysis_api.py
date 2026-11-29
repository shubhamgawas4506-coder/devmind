from uuid import UUID, uuid4

import pytest
from test_repositories import base, csrf, make_archive, upload

from backend.database.session import get_session_factory
from backend.models.analysis import RepositoryAnalysis
from backend.services.analysis_service import (
    ANALYSIS_SLOTS,
    analysis_limiter,
)


@pytest.fixture
def analysis_repo(accounts):
    owner, member, outsider, workspace = accounts

    archive = make_archive(
        {
            "main.py": ("import helper\ndef run(value):\n    return eval(value)\n"),
            "helper.py": "def helper():\n    pass",
        }
    )

    response = upload(
        owner,
        workspace,
        data=archive,
    )

    assert response.status_code == 201

    repository_id = response.json()["repository"]["id"]

    url = base(workspace) + "/" + repository_id + "/analyses"

    yield owner, member, outsider, url

    with analysis_limiter.lock:
        analysis_limiter.events.clear()


def test_analysis_creation(analysis_repo):
    owner, _, _, url = analysis_repo

    response = owner.post(url, headers=csrf(owner))

    assert response.status_code == 201

    body = response.json()

    assert body["status"] == "completed"
    assert body["summary"]["functions"] == 2
    assert body["summary"]["security_findings"] == 1
    assert "result" not in body


def test_analysis_history(analysis_repo):
    owner, _, _, url = analysis_repo

    created = owner.post(url, headers=csrf(owner)).json()

    response = owner.get(url)

    assert response.status_code == 200
    assert response.json()[0]["id"] == created["id"]
    assert "result" not in response.json()[0]


def test_latest_analysis(analysis_repo):
    owner, _, _, url = analysis_repo

    assert (
        owner.post(
            url,
            headers=csrf(owner),
        ).status_code
        == 201
    )

    response = owner.get(url + "/latest")

    assert response.status_code == 200

    result = response.json()["result"]

    assert result["architecture"]["edges"]
    assert result["findings"][0]["rule_id"] == "SEC001"


def test_analysis_details(analysis_repo):
    owner, _, _, url = analysis_repo

    created = owner.post(url, headers=csrf(owner)).json()

    response = owner.get(url + "/" + created["id"])

    assert response.status_code == 200
    assert response.json()["id"] == created["id"]


def test_empty_history(analysis_repo):
    owner, _, _, url = analysis_repo

    assert owner.get(url).json() == []
    assert owner.get(url + "/latest").status_code == 404


def test_csrf_required(analysis_repo):
    owner, _, _, url = analysis_repo

    assert owner.post(url).status_code == 403


def test_outsider_access_denied(analysis_repo):
    _, _, outsider, url = analysis_repo

    assert outsider.get(url).status_code == 404

    assert (
        outsider.post(
            url,
            headers=csrf(outsider),
        ).status_code
        == 404
    )


def test_member_can_analyze(analysis_repo):
    _, member, _, url = analysis_repo

    assert (
        member.post(
            url,
            headers=csrf(member),
        ).status_code
        == 201
    )


def test_member_can_read(analysis_repo):
    owner, member, _, url = analysis_repo

    assert (
        owner.post(
            url,
            headers=csrf(owner),
        ).status_code
        == 201
    )

    assert member.get(url + "/latest").status_code == 200


def test_unknown_analysis(analysis_repo):
    owner, _, _, url = analysis_repo

    assert owner.get(url + "/" + str(uuid4())).status_code == 404


def test_analysis_persisted(analysis_repo):
    owner, _, _, url = analysis_repo

    created = owner.post(url, headers=csrf(owner)).json()

    with get_session_factory(testing=True)() as db:
        record = db.get(
            RepositoryAnalysis,
            UUID(created["id"]),
        )

        assert record is not None
        assert record.result["findings"]


def test_repository_delete_cascades(analysis_repo):
    owner, _, _, url = analysis_repo

    created = owner.post(url, headers=csrf(owner)).json()

    repository_url = url.removesuffix("/analyses")

    assert (
        owner.delete(
            repository_url,
            headers=csrf(owner),
        ).status_code
        == 200
    )

    with get_session_factory(testing=True)() as db:
        assert (
            db.get(
                RepositoryAnalysis,
                UUID(created["id"]),
            )
            is None
        )


def test_analysis_capacity_limit(analysis_repo):
    owner, _, _, url = analysis_repo

    assert ANALYSIS_SLOTS.acquire(blocking=False)

    try:
        response = owner.post(
            url,
            headers=csrf(owner),
        )

        assert response.status_code == 429

    finally:
        ANALYSIS_SLOTS.release()


def test_analysis_rate_limit(analysis_repo):
    owner, _, _, url = analysis_repo

    for _ in range(3):
        assert (
            owner.post(
                url,
                headers=csrf(owner),
            ).status_code
            == 201
        )

    assert (
        owner.post(
            url,
            headers=csrf(owner),
        ).status_code
        == 429
    )


def test_unauthenticated_analysis(client):
    url = f"/api/v1/workspaces/{uuid4()}/repositories/{uuid4()}/analyses"

    assert client.get(url).status_code == 401
    assert client.post(url).status_code == 401


def test_analysis_history_retention(analysis_repo):
    owner, _, _, url = analysis_repo
    created = []

    for _ in range(7):
        with analysis_limiter.lock:
            analysis_limiter.events.clear()

        response = owner.post(url, headers=csrf(owner))
        assert response.status_code == 201
        created.append(response.json()["id"])

    response = owner.get(url)
    assert response.status_code == 200

    retained = [item["id"] for item in response.json()]

    assert retained == list(reversed(created[-5:]))
    assert owner.get(url + "/" + created[0]).status_code == 404
    assert owner.get(url + "/latest").json()["id"] == created[-1]


def test_cross_repository_analysis_isolation(analysis_repo):
    owner, _, _, url = analysis_repo

    response = owner.post(url, headers=csrf(owner))
    assert response.status_code == 201
    analysis_id = response.json()["id"]

    workspace = url.split("/workspaces/")[1].split("/")[0]

    imported = upload(
        owner,
        workspace,
        data=make_archive({"other.py": "print(123)"}),
    )

    assert imported.status_code == 201

    other_id = imported.json()["repository"]["id"]
    other_url = base(workspace) + "/" + other_id + "/analyses"

    assert owner.get(other_url).json() == []
    assert owner.get(other_url + "/" + analysis_id).status_code == 404
