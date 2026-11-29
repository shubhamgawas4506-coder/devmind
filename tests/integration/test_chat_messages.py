"""Persistent assistant message integration tests."""

from uuid import UUID

import pytest
from sqlalchemy import func, select
from test_repositories import csrf, make_archive, upload

from backend.api.v1.chats import message_limiter
from backend.database.session import get_session_factory
from backend.models.chat import ChatMessage
from backend.services import chat_service


@pytest.fixture(autouse=True)
def reset_limiter():
    with message_limiter.lock:
        message_limiter.events.clear()

    yield

    with message_limiter.lock:
        message_limiter.events.clear()


@pytest.fixture
def conversation(accounts):
    owner, member, outsider, workspace = accounts
    url = f"/api/v1/workspaces/{workspace}/assistant/chats"

    response = owner.post(
        url,
        headers=csrf(owner),
        json={},
    )

    assert response.status_code == 201, response.text

    target = url + "/" + response.json()["id"]

    return owner, member, outsider, workspace, target


def send(client, target, question="Hello"):
    return client.post(
        target + "/messages",
        headers=csrf(client),
        json={"question": question},
    )


def test_persistent_pair(conversation):
    owner, _, _, _, target = conversation

    response = send(owner, target)
    assert response.status_code == 201, response.text

    body = response.json()
    messages = body["messages"]

    assert len(messages) == 2
    assert messages[0]["role"] == "user"
    assert messages[1]["role"] == "assistant"
    assert messages[0]["position"] == 1
    assert messages[1]["position"] == 2
    assert messages[1]["generation"]["mode"] == "local"
    assert messages[1]["generation"]["api_calls"] == 0
    assert body["conversation"]["title"] == "Hello"

    assert owner.get(target).json()["messages"] == messages

    with get_session_factory(testing=True)() as db:
        assert (
            db.get(
                ChatMessage,
                UUID(messages[1]["id"]),
            )
            is not None
        )


def test_followup_order(conversation):
    owner, _, _, _, target = conversation

    assert send(owner, target).status_code == 201
    assert send(owner, target, "Explain Python").status_code == 201

    messages = owner.get(target).json()["messages"]

    assert [item["position"] for item in messages] == [1, 2, 3, 4]
    assert [item["role"] for item in messages] == [
        "user",
        "assistant",
        "user",
        "assistant",
    ]


def test_private_messages(conversation):
    owner, member, outsider, _, target = conversation

    assert send(owner, target).status_code == 201
    assert send(member, target).status_code == 404
    assert send(outsider, target).status_code == 404
    assert member.get(target).status_code == 404
    assert outsider.get(target).status_code == 404


def test_message_csrf(conversation):
    owner, _, _, _, target = conversation

    response = owner.post(
        target + "/messages",
        json={"question": "Hello"},
    )

    assert response.status_code == 403


@pytest.mark.parametrize(
    "payload",
    [
        {"question": ""},
        {"question": " "},
        {"question": "x" * 501},
        {"question": 123},
        {"question": "Hello", "allow_cloud": "true"},
        {"question": "Hello", "role": "assistant"},
    ],
)
def test_invalid_message(conversation, payload):
    owner, _, _, _, target = conversation

    response = owner.post(
        target + "/messages",
        headers=csrf(owner),
        json=payload,
    )

    assert response.status_code == 422
    assert owner.get(target).json()["messages"] == []


def test_message_limit(conversation, monkeypatch):
    owner, _, _, _, target = conversation

    monkeypatch.setattr(chat_service, "MAX_MESSAGES", 2)

    assert send(owner, target).status_code == 201
    assert send(owner, target).status_code == 409
    assert len(owner.get(target).json()["messages"]) == 2


def test_busy_assistant(conversation):
    owner, _, _, _, target = conversation

    assert chat_service.message_slots.acquire(blocking=False)

    try:
        assert send(owner, target).status_code == 429
    finally:
        chat_service.message_slots.release()

    assert owner.get(target).json()["messages"] == []


def test_empty_generation_is_atomic(conversation, monkeypatch):
    owner, _, _, _, target = conversation

    monkeypatch.setattr(
        chat_service,
        "generate_local",
        lambda *args: {"answer": ""},
    )

    assert send(owner, target).status_code == 503
    assert owner.get(target).json()["messages"] == []


def test_repository_message(accounts):
    owner, _, _, workspace = accounts

    uploaded = upload(
        owner,
        workspace,
        data=make_archive(
            {
                "calculator.py": (
                    "def calculate_total(values):\n    return sum(values)\n"
                ),
            }
        ),
    )

    assert uploaded.status_code == 201, uploaded.text

    repository_id = uploaded.json()["repository"]["id"]
    url = f"/api/v1/workspaces/{workspace}/assistant/chats"

    created = owner.post(
        url,
        headers=csrf(owner),
        json={"repository_id": repository_id},
    )

    assert created.status_code == 201, created.text

    target = url + "/" + created.json()["id"]

    response = send(
        owner,
        target,
        "Explain calculate_total",
    )

    assert response.status_code == 201, response.text

    answer = response.json()["messages"][1]

    assert answer["generation"]["api_calls"] == 0
    assert answer["citations"]

    for citation in answer["citations"]:
        assert citation["path"] == "calculator.py"
        assert citation["source_verified"] is True
        assert len(citation["source_fingerprint"]) == 64


def test_message_cascade(conversation):
    owner, _, _, _, target = conversation

    response = send(owner, target)
    assert response.status_code == 201

    session_id = UUID(response.json()["conversation"]["id"])

    assert (
        owner.delete(
            target,
            headers=csrf(owner),
        ).status_code
        == 204
    )

    with get_session_factory(testing=True)() as db:
        count = db.scalar(
            select(func.count(ChatMessage.id)).where(
                ChatMessage.session_id == session_id,
            )
        )

        assert count == 0


def test_oversized_request(conversation):
    owner, _, _, _, target = conversation

    response = owner.post(
        target + "/messages",
        headers=csrf(owner),
        json={"question": "x" * (129 * 1024)},
    )

    assert response.status_code == 413
    assert owner.get(target).json()["messages"] == []


def test_rate_limit(conversation):
    owner, _, _, _, target = conversation

    for _ in range(10):
        assert send(owner, target).status_code == 201

    assert send(owner, target).status_code == 429
    assert len(owner.get(target).json()["messages"]) == 20


def test_deleted_conversation_during_generation(
    conversation,
    monkeypatch,
):
    owner, _, _, _, target = conversation
    session_id = UUID(target.rsplit("/", 1)[-1])

    def generate(db, workspace_id, user_id, repository_id, question):
        chat_service.delete_chat(
            db,
            workspace_id,
            user_id,
            session_id,
        )
        return {"answer": "Generated answer"}

    monkeypatch.setattr(chat_service, "generate_local", generate)

    assert send(owner, target).status_code == 404
    assert owner.get(target).status_code == 404


def test_cloud_requires_explicit_consent(conversation, monkeypatch):
    owner, _, _, _, target = conversation

    def forbidden(*args, **kwargs):
        pytest.fail("Cloud generation invoked without consent")

    monkeypatch.setattr(
        chat_service,
        "enhance_assistant",
        forbidden,
    )

    assert send(owner, target).status_code == 201


def test_cloud_persistent_history(conversation, monkeypatch):
    owner, _, _, _, target = conversation

    assert send(owner, target, "Explain Python").status_code == 201

    captured = {}

    def enhance(db, repository_id, question, history, local, **kwargs):
        captured["history"] = history
        captured["question"] = question

        return {
            **local,
            "answer": "Generated engineering answer.",
            "mode": "ai",
            "api_calls": 1,
            "provider": "groq",
            "model": "test-model",
            "duration_ms": 100,
            "input_tokens": 50,
            "output_tokens": 25,
            "ai_status": "completed",
        }

    monkeypatch.setattr(
        chat_service,
        "enhance_assistant",
        enhance,
    )

    response = owner.post(
        target + "/messages",
        headers=csrf(owner),
        json={
            "question": "Explain it further",
            "allow_cloud": True,
        },
    )

    assert response.status_code == 201, response.text
    assert captured["history"][0]["content"] == "Explain Python"
    assert captured["question"] == "Explain it further"

    message = response.json()["messages"][1]

    assert message["generation"]["provider"] == "groq"
    assert message["generation"]["mode"] == "ai"
    assert message["generation"]["output_tokens"] == 25
    assert owner.get(target).json()["messages"][-1] == message


def test_cloud_sensitive_question(conversation, monkeypatch):
    from backend.services import assistant_cloud_service

    owner, _, _, _, target = conversation

    def forbidden(*args, **kwargs):
        pytest.fail("Sensitive question reached provider")

    monkeypatch.setattr(
        assistant_cloud_service.generation_router,
        "generate",
        forbidden,
    )

    monkeypatch.setattr(
        assistant_cloud_service.lite_service,
        "reserve_credit",
        forbidden,
    )

    response = owner.post(
        target + "/messages",
        headers=csrf(owner),
        json={
            "question": 'Explain password = "synthetic-secret"',
            "allow_cloud": True,
        },
    )

    assert response.status_code == 201, response.text

    metadata = response.json()["messages"][1]["generation"]

    assert metadata["ai_status"] == "question_policy_blocked"
    assert metadata["api_calls"] == 0
    assert metadata["ai_credit_reserved"] is False
