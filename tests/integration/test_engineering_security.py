"""Patch ownership, CSRF and external lookup consent."""

import hashlib
from uuid import uuid4

import pytest
from test_repositories import csrf, make_archive, upload

from backend.api.v1 import patch_tools


@pytest.fixture
def project(accounts):
    owner, member, outsider, workspace = accounts

    original = "value = 1\n"

    response = upload(
        owner,
        workspace,
        make_archive(
            {
                "main.py": original,
                "requirements.txt": "requests==2.19.0\n",
            }
        ),
    )

    assert response.status_code == 201

    repository = response.json()["repository"]["id"]
    base = f"/api/v1/workspaces/{workspace}/repositories/{repository}"

    files = owner.get(base + "/files").json()
    source = next(item for item in files if item["path"] == "main.py")

    payload = {
        "file_id": source["id"],
        "original_hash": hashlib.sha256(original.encode()).hexdigest(),
        "modified": "value = 2\n",
    }

    return owner, member, outsider, base, payload


def test_patch_history_is_private(project):
    owner, member, outsider, base, payload = project

    saved = owner.post(
        base + "/patch-history",
        headers=csrf(owner),
        json=payload,
    )

    assert saved.status_code == 201, saved.text

    path = base + "/patch-history/" + saved.json()["id"]

    assert owner.get(path).json()["modified"] == payload["modified"]
    assert member.get(path).status_code == 404
    assert outsider.get(path).status_code == 404

    assert member.delete(path, headers=csrf(member)).status_code == 404

    assert member.get(base + "/patch-history").json()["patches"] == []

    assert owner.delete(path).status_code == 403
    assert owner.delete(path, headers=csrf(owner)).status_code == 204


def test_patch_rejects_stale_source(project):
    owner, _, _, base, payload = project
    payload["original_hash"] = "0" * 64

    response = owner.post(
        base + "/patch-history",
        headers=csrf(owner),
        json=payload,
    )

    assert response.status_code == 409


def test_patch_rejects_unknown_file(project):
    owner, _, _, base, payload = project
    payload["file_id"] = str(uuid4())

    response = owner.post(
        base + "/patch-preview",
        headers=csrf(owner),
        json=payload,
    )

    assert response.status_code == 404


def test_patch_requires_csrf(project):
    owner, _, _, base, payload = project

    response = owner.post(
        base + "/patch-history",
        json=payload,
    )

    assert response.status_code == 403


def test_invalid_patch_cannot_be_saved(project):
    owner, _, _, base, payload = project
    payload["modified"] = "def broken("

    response = owner.post(
        base + "/patch-history",
        headers=csrf(owner),
        json=payload,
    )

    assert response.status_code == 422


def test_advisory_consent_and_isolation(project, monkeypatch):
    owner, _, outsider, base, _ = project
    calls = []

    def fake_lookup(packages):
        calls.extend(packages)
        return [
            {
                **item,
                "advisories": ["TEST-ADVISORY"],
                "pagination_required": False,
            }
            for item in packages
        ]

    monkeypatch.setattr(patch_tools, "query_osv", fake_lookup)

    path = base + "/dependency-advisories"

    assert (
        owner.post(
            path,
            headers=csrf(owner),
            json={"allow_external": False},
        ).status_code
        == 403
    )

    assert (
        outsider.post(
            path,
            headers=csrf(outsider),
            json={"allow_external": True},
        ).status_code
        == 404
    )

    assert not calls

    response = owner.post(
        path,
        headers=csrf(owner),
        json={"allow_external": True},
    )

    assert response.status_code == 200
    assert response.json()["checked"] == 1
    assert response.json()["ai_calls"] == 0
    assert calls[0]["name"] == "requests"
