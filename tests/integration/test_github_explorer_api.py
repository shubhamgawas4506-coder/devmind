from test_repositories import csrf

from backend.api.v1 import github_explorer


def test_github_explorer_authorization(accounts, monkeypatch):
    owner, member, outsider, workspace = accounts
    calls = []

    def fake_explore(*args):
        calls.append(args)
        return {"resource": "branches", "items": []}

    monkeypatch.setattr(github_explorer, "explore", fake_explore)

    path = f"/api/v1/workspaces/{workspace}/github/explore"

    payload = {
        "url": "https://github.com/owner/project",
        "resource": "branches",
    }

    assert owner.post(path, json=payload).status_code == 403

    assert outsider.post(path, headers=csrf(outsider), json=payload).status_code == 404

    assert not calls

    assert member.post(path, headers=csrf(member), json=payload).status_code == 200

    assert len(calls) == 1
