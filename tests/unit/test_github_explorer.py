import pytest

from backend.services import github_explorer as explorer
from backend.services.github_service import GitHubImportError


def test_account(monkeypatch):
    monkeypatch.setattr(
        explorer,
        "github_get",
        lambda *args: ({"login": "developer"}, {"remaining": "50"}),
    )

    assert explorer.account("test_token")["login"] == "developer"


def test_account_requires_token():
    with pytest.raises(GitHubImportError):
        explorer.account(None)


def test_repository(monkeypatch):
    monkeypatch.setattr(
        explorer,
        "github_get",
        lambda *args: (
            {"full_name": "owner/project", "private": True},
            {},
        ),
    )

    result = explorer.explore("https://github.com/owner/project", "repository")

    assert result["repository"]["private"] is True


def test_branches(monkeypatch):
    monkeypatch.setattr(
        explorer,
        "github_get",
        lambda *args: (
            [{"name": "main", "commit": {"sha": "abc"}}],
            {},
        ),
    )

    result = explorer.explore("https://github.com/owner/project", "branches")

    assert result["items"][0]["title"] == "main"


def test_issues_exclude_pull_requests(monkeypatch):
    monkeypatch.setattr(
        explorer,
        "github_get",
        lambda *args: (
            [
                {"number": 1, "title": "Bug"},
                {"number": 2, "pull_request": {}},
            ],
            {},
        ),
    )

    result = explorer.explore("https://github.com/owner/project", "issues")

    assert len(result["items"]) == 1


def test_reject_external_url():
    with pytest.raises(GitHubImportError):
        explorer.explore("https://example.com/a/b", "repository")


def test_reject_unsupported_resource():
    with pytest.raises(GitHubImportError):
        explorer.explore("https://github.com/owner/project", "delete")
