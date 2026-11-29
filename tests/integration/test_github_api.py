import io
import zipfile
from uuid import uuid4

from test_repositories import base, csrf

from backend.analysis.archive_reader import read_archive
from backend.api.v1 import github
from backend.services.github_service import GitHubImportError


def fake_repository(*args, **kwargs):
    stream = io.BytesIO()

    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr("main.py", "print(123)")

    return {
        "name": "github-project",
        "description": "GitHub test repository",
        "source_url": "https://github.com/example/project",
        "branch": "main",
        "snapshot": read_archive(stream.getvalue()),
    }


def test_github_import_persisted(accounts, monkeypatch):
    owner, _, _, workspace = accounts

    monkeypatch.setattr(github, "fetch_repository", fake_repository)

    response = owner.post(
        base(workspace) + "/import/github",
        headers=csrf(owner),
        json={
            "url": "https://github.com/example/project",
            "token": "test-token",
        },
    )

    assert response.status_code == 201

    repository = response.json()["repository"]

    assert repository["source_type"] == "github"
    assert repository["branch"] == "main"
    assert repository["file_count"] == 1
    assert "test-token" not in response.text

    details = owner.get(base(workspace) + "/" + repository["id"])

    assert details.status_code == 200
    assert details.json()["source_type"] == "github"


def test_outsider_cannot_import(accounts, monkeypatch):
    _, _, outsider, workspace = accounts

    def forbidden(*args, **kwargs):
        raise AssertionError("Network call not allowed")

    monkeypatch.setattr(github, "fetch_repository", forbidden)

    response = outsider.post(
        base(workspace) + "/import/github",
        headers=csrf(outsider),
        json={"url": "https://github.com/example/project"},
    )

    assert response.status_code == 404


def test_github_import_requires_csrf(accounts):
    owner, _, _, workspace = accounts

    response = owner.post(
        base(workspace) + "/import/github",
        json={"url": "https://github.com/example/project"},
    )

    assert response.status_code == 403


def test_failed_import_not_persisted(accounts, monkeypatch):
    owner, _, _, workspace = accounts

    def fail(*args, **kwargs):
        raise GitHubImportError("Import failed")

    monkeypatch.setattr(github, "fetch_repository", fail)

    response = owner.post(
        base(workspace) + "/import/github",
        headers=csrf(owner),
        json={"url": "https://github.com/example/project"},
    )

    assert response.status_code == 422
    assert owner.get(base(workspace)).json() == []


def test_github_import_requires_authentication(client):
    response = client.post(
        base(uuid4()) + "/import/github",
        json={"url": "https://github.com/example/project"},
    )

    assert response.status_code == 401
