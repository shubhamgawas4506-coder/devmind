import pytest
from test_repositories import base, csrf, make_archive, upload


@pytest.fixture
def searchable(accounts):
    owner, member, outsider, workspace = accounts

    archive = make_archive(
        {
            "auth.py": ("def validate_token(token):\n    return bool(token)\n"),
            "dashboard.py": ("def render_dashboard():\n    return 'dashboard'\n"),
        }
    )

    response = upload(
        owner,
        workspace,
        data=archive,
    )

    assert response.status_code == 201

    repository_id = response.json()["repository"]["id"]

    url = base(workspace) + "/" + repository_id + "/lite/ask"

    return owner, member, outsider, url


def ask(client, url, question="validate_token"):
    return client.post(
        url,
        headers=csrf(client),
        json={
            "question": question,
            "allow_cloud": False,
            "history": [],
        },
    )


def test_persistent_lite_search(searchable):
    owner, _, _, url = searchable

    response = ask(owner, url)

    assert response.status_code == 200

    body = response.json()

    assert body["retrieval"] == "persistent_bm25"
    assert body["mode"] == "local"
    assert body["api_calls"] == 0
    assert body["sources"][0]["path"] == "auth.py"
    assert body["sources"][0]["symbol"] == "validate_token"


def test_member_can_search(searchable):
    _, member, _, url = searchable

    assert ask(member, url).status_code == 200


def test_outsider_cannot_search(searchable):
    _, _, outsider, url = searchable

    assert ask(outsider, url).status_code == 404


def test_csrf_required(searchable):
    owner, _, _, url = searchable

    response = owner.post(
        url,
        json={"question": "validate_token"},
    )

    assert response.status_code == 403


def test_no_match(searchable):
    owner, _, _, url = searchable

    response = ask(
        owner,
        url,
        "zzzxxyyunknown",
    )

    assert response.status_code == 200
    assert response.json()["sources"] == []
    assert response.json()["api_calls"] == 0
