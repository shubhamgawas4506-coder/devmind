import io
import zipfile
from uuid import uuid4

import pytest

from backend.database.session import get_session_factory
from backend.models.repository import RepositoryFile


def make_archive(entries=None):
    stream = io.BytesIO()

    if entries is None:
        entries = {
            "main.py": "print(123)",
            "README.md": "Repository documentation",
            ".env": "SECRET=private",
        }

    with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in entries.items():
            archive.writestr(name, content)

    return stream.getvalue()


def csrf(client):
    return {"X-CSRF-Token": client.cookies.get("devmind_csrf")}


def base(workspace):
    return f"/api/v1/workspaces/{workspace}/repositories"


def upload(
    client,
    workspace,
    data=None,
    filename="project.zip",
    with_csrf=True,
):
    return client.post(
        base(workspace) + "/import/zip",
        headers=csrf(client) if with_csrf else {},
        data={"name": "Example Project"},
        files={
            "file": (
                filename,
                make_archive() if data is None else data,
                "application/zip",
            )
        },
    )


@pytest.fixture
def imported(accounts):
    owner, member, outsider, workspace = accounts

    response = upload(owner, workspace)

    assert response.status_code == 201

    repository = response.json()["repository"]

    return (
        owner,
        member,
        outsider,
        workspace,
        repository,
    )


def test_zip_import(accounts):
    owner, _, _, workspace = accounts
    response = upload(owner, workspace)

    assert response.status_code == 201

    body = response.json()

    assert body["repository"]["file_count"] == 2
    assert body["repository"]["status"] == "ready"
    assert body["skipped_files"] == 1


def test_list_repositories(imported):
    owner, _, _, workspace, repository = imported

    response = owner.get(base(workspace))

    assert response.status_code == 200
    assert response.json()[0]["id"] == repository["id"]


def test_repository_details(imported):
    owner, _, _, workspace, repository = imported

    response = owner.get(base(workspace) + "/" + repository["id"])

    assert response.status_code == 200
    assert response.json()["name"] == "Example Project"


def test_repository_files(imported):
    owner, _, _, workspace, repository = imported

    response = owner.get(base(workspace) + "/" + repository["id"] + "/files")

    assert response.status_code == 200

    files = response.json()

    assert len(files) == 2
    assert all("content" not in item for item in files)
    assert all(item["path"] != ".env" for item in files)


def test_source_content(imported):
    owner, _, _, workspace, repository = imported

    url = base(workspace) + "/" + repository["id"] + "/files"

    files = owner.get(url).json()

    source = next(item for item in files if item["path"] == "main.py")

    response = owner.get(url + "/" + source["id"])

    assert response.status_code == 200
    assert response.json()["content"] == "print(123)"


def test_repository_statistics(imported):
    owner, _, _, workspace, repository = imported

    response = owner.get(base(workspace) + "/" + repository["id"] + "/statistics")

    assert response.status_code == 200
    assert response.json()["file_count"] == 2

    assert {item["language"] for item in response.json()["languages"]} == {
        "Python",
        "Markdown",
    }


def test_repository_update(imported):
    owner, _, _, workspace, repository = imported

    response = owner.patch(
        base(workspace) + "/" + repository["id"],
        headers=csrf(owner),
        json={"name": "Renamed Project"},
    )

    assert response.status_code == 200
    assert response.json()["name"] == "Renamed Project"


def test_repository_delete(imported):
    owner, _, _, workspace, repository = imported

    url = base(workspace) + "/" + repository["id"]

    source_ids = [item["id"] for item in owner.get(url + "/files").json()]

    response = owner.delete(url, headers=csrf(owner))

    assert response.status_code == 200
    assert owner.get(url).status_code == 404

    with get_session_factory(testing=True)() as db:
        from uuid import UUID

        for source_id in source_ids:
            assert db.get(RepositoryFile, UUID(source_id)) is None


def test_outsider_cannot_read(imported):
    _, _, outsider, workspace, repository = imported

    url = base(workspace) + "/" + repository["id"]

    assert outsider.get(url).status_code == 404
    assert outsider.get(url + "/files").status_code == 404


def test_member_can_import(accounts):
    _, member, _, workspace = accounts

    assert upload(member, workspace).status_code == 201


def test_member_cannot_delete(imported):
    _, member, _, workspace, repository = imported

    response = member.delete(
        base(workspace) + "/" + repository["id"],
        headers=csrf(member),
    )

    assert response.status_code == 403


def test_import_requires_csrf(accounts):
    owner, _, _, workspace = accounts

    response = upload(owner, workspace, with_csrf=False)

    assert response.status_code == 403


def test_invalid_archive_rejected(accounts):
    owner, _, _, workspace = accounts

    response = upload(owner, workspace, data=b"not a zip")

    assert response.status_code == 422
    assert owner.get(base(workspace)).json() == []


def test_invalid_extension_rejected(accounts):
    owner, _, _, workspace = accounts

    response = upload(owner, workspace, filename="project.exe")

    assert response.status_code == 415


def test_unsafe_archive_rejected(accounts):
    owner, _, _, workspace = accounts

    response = upload(
        owner,
        workspace,
        data=make_archive({"../outside.py": "print(1)"}),
    )

    assert response.status_code == 422


def test_unauthenticated_repository_access(client):
    response = client.get(base(uuid4()))

    assert response.status_code == 401
