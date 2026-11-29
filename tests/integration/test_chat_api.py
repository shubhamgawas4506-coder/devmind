"""Assistant conversation isolation and persistence tests."""

from uuid import UUID, uuid4

import pytest
from test_repositories import csrf, make_archive, upload

from backend.database.session import get_session_factory
from backend.models.chat import ChatMessage, ChatSession
from backend.services import chat_service


@pytest.fixture
def chat_accounts(accounts):
    owner, member, outsider, workspace = accounts

    url = f"/api/v1/workspaces/{workspace}/assistant/chats"

    return owner, member, outsider, workspace, url


def create(client, url, payload=None):
    return client.post(
        url,
        headers=csrf(client),
        json=payload if payload is not None else {},
    )


def test_create_and_read(chat_accounts):
    owner, _, _, _, url = chat_accounts

    response = create(owner, url)

    assert response.status_code == 201, response.text

    body = response.json()
    assert body["title"] == "New conversation"
    assert body["repository_id"] is None

    detail = owner.get(url + "/" + body["id"])

    assert detail.status_code == 200
    assert detail.json()["messages"] == []

    history = owner.get(url).json()["conversations"]

    assert len(history) == 1
    assert history[0]["id"] == body["id"]

    with get_session_factory(testing=True)() as db:
        assert db.get(ChatSession, UUID(body["id"])) is not None


def test_private_from_workspace_member(chat_accounts):
    owner, member, _, _, url = chat_accounts

    response = create(owner, url)
    assert response.status_code == 201

    target = url + "/" + response.json()["id"]

    assert member.get(url).json()["conversations"] == []
    assert member.get(target).status_code == 404

    assert (
        member.patch(
            target,
            headers=csrf(member),
            json={"title": "Unauthorized"},
        ).status_code
        == 404
    )

    assert (
        member.delete(
            target,
            headers=csrf(member),
        ).status_code
        == 404
    )


def test_outsider_denied(chat_accounts):
    owner, _, outsider, _, url = chat_accounts

    response = create(owner, url)
    assert response.status_code == 201

    target = url + "/" + response.json()["id"]

    assert outsider.get(url).status_code == 404
    assert outsider.get(target).status_code == 404
    assert create(outsider, url).status_code == 404


def test_rename_and_delete(chat_accounts):
    owner, _, _, _, url = chat_accounts

    response = create(owner, url)
    assert response.status_code == 201

    target = url + "/" + response.json()["id"]

    renamed = owner.patch(
        target,
        headers=csrf(owner),
        json={"title": "Engineering discussion"},
    )

    assert renamed.status_code == 200
    assert renamed.json()["title"] == "Engineering discussion"

    assert (
        owner.delete(
            target,
            headers=csrf(owner),
        ).status_code
        == 204
    )

    assert owner.get(target).status_code == 404


def test_csrf_protection(chat_accounts):
    owner, _, _, _, url = chat_accounts

    assert owner.post(url, json={}).status_code == 403

    response = create(owner, url)
    assert response.status_code == 201

    target = url + "/" + response.json()["id"]

    assert (
        owner.patch(
            target,
            json={"title": "Blocked"},
        ).status_code
        == 403
    )

    assert owner.delete(target).status_code == 403


@pytest.mark.parametrize(
    "payload",
    [
        {"title": ""},
        {"title": "   "},
        {"title": "x" * 121},
        {"title": 123},
        {"user_id": str(uuid4())},
        {"repository_id": "invalid"},
    ],
)
def test_invalid_payload(chat_accounts, payload):
    owner, _, _, _, url = chat_accounts

    assert create(owner, url, payload).status_code == 422


def test_repository_conversation(chat_accounts):
    owner, _, _, workspace, url = chat_accounts

    uploaded = upload(
        owner,
        workspace,
        data=make_archive({"main.py": "print(1)"}),
    )

    assert uploaded.status_code == 201, uploaded.text

    repository_id = uploaded.json()["repository"]["id"]

    response = create(
        owner,
        url,
        {"repository_id": repository_id},
    )

    assert response.status_code == 201, response.text
    assert response.json()["repository_id"] == repository_id


def test_missing_repository(chat_accounts):
    owner, _, _, _, url = chat_accounts

    assert (
        create(
            owner,
            url,
            {"repository_id": str(uuid4())},
        ).status_code
        == 404
    )


def test_session_limit(chat_accounts, monkeypatch):
    owner, _, _, _, url = chat_accounts

    monkeypatch.setattr(chat_service, "MAX_SESSIONS", 2)

    assert create(owner, url).status_code == 201
    assert create(owner, url).status_code == 201
    assert create(owner, url).status_code == 409


def test_message_order_and_cascade(chat_accounts):
    owner, _, _, _, url = chat_accounts

    response = create(owner, url)
    assert response.status_code == 201

    session_id = UUID(response.json()["id"])
    message_id = uuid4()

    with get_session_factory(testing=True)() as db:
        db.add(
            ChatMessage(
                id=message_id,
                session_id=session_id,
                position=2,
                role="assistant",
                content="Test answer",
                citations=[],
                generation={"mode": "local"},
            )
        )

        db.add(
            ChatMessage(
                session_id=session_id,
                position=1,
                role="user",
                content="Test question",
                citations=[],
                generation={},
            )
        )

        db.commit()

    target = url + "/" + str(session_id)

    messages = owner.get(target).json()["messages"]

    assert [item["position"] for item in messages] == [1, 2]
    assert messages[1]["generation"]["mode"] == "local"

    assert (
        owner.delete(
            target,
            headers=csrf(owner),
        ).status_code
        == 204
    )

    with get_session_factory(testing=True)() as db:
        assert db.get(ChatMessage, message_id) is None
