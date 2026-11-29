import pytest

from backend.services import github_explorer as explorer
from backend.services.github_service import GitHubImportError

URL = "https://github.com/pallets/itsdangerous"


def test_pull_detail(monkeypatch):
    monkeypatch.setattr(
        explorer,
        "github_get",
        lambda *args: ({"title": "Fix", "merged": True}, {}),
    )

    result = explorer.inspect_github(URL, "pull_detail", number=1)

    assert result["detail"]["merged"] is True
    assert result["detail"]["title"] == "Fix"


def test_pull_files(monkeypatch):
    monkeypatch.setattr(
        explorer,
        "github_get",
        lambda *args: (
            [{"filename": "main.py", "patch": "+hello"}],
            {},
        ),
    )

    result = explorer.inspect_github(URL, "pull_files", number=1)

    assert result["files"][0]["patch"] == "+hello"


def test_patch_limits():
    result = explorer.serialize_changed_files(
        [{"filename": "a.py", "patch": "x" * 20000}]
    )[0]

    assert result["patch_truncated"]
    assert len(result["patch"]) == 16000


def test_missing_patch():
    result = explorer.serialize_changed_files([{"filename": "image.png"}])[0]

    assert not result["patch_available"]


@pytest.mark.parametrize("number", [None, 0, -1, True])
def test_invalid_number(number):
    with pytest.raises(GitHubImportError):
        explorer.inspect_github(URL, "pull_detail", number=number)


def test_invalid_compare():
    with pytest.raises(GitHubImportError):
        explorer.inspect_github(URL, "compare", base="../user", head="a" * 40)


def test_compare(monkeypatch):
    monkeypatch.setattr(
        explorer,
        "github_get",
        lambda *args: (
            {"status": "ahead", "ahead_by": 2, "files": []},
            {},
        ),
    )

    result = explorer.inspect_github(URL, "compare", base="a" * 40, head="b" * 40)

    assert result["detail"]["ahead_by"] == 2


def test_issue_rejects_pull_request(monkeypatch):
    monkeypatch.setattr(
        explorer,
        "github_get",
        lambda *args: ({"pull_request": {}}, {}),
    )

    with pytest.raises(GitHubImportError):
        explorer.inspect_github(URL, "issue_detail", number=1)
