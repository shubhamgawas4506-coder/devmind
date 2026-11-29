"""Owner-isolated conversation persistence."""

from datetime import datetime, timezone
from threading import BoundedSemaphore

from fastapi import HTTPException
from sqlalchemy import func, select

from backend.models.chat import ChatMessage, ChatSession
from backend.services.assistant_cloud_service import enhance_assistant
from backend.services.repository_service import require_repository
from backend.services.workspace_service import require_workspace

MAX_SESSIONS = 50
MAX_MESSAGES = 200


def serialize_session(session):
    return {
        "id": session.id,
        "workspace_id": session.workspace_id,
        "repository_id": session.repository_id,
        "title": session.title,
        "created_at": session.created_at,
        "updated_at": session.updated_at,
    }


def serialize_message(message):
    return {
        "id": message.id,
        "position": message.position,
        "role": message.role,
        "content": message.content,
        "citations": message.citations,
        "generation": message.generation,
        "created_at": message.created_at,
    }


def require_chat(
    db,
    workspace_id,
    user_id,
    session_id,
    lock=False,
):
    require_workspace(
        db,
        workspace_id,
        user_id,
        lock=lock,
    )

    query = select(ChatSession).where(
        ChatSession.id == session_id,
        ChatSession.workspace_id == workspace_id,
        ChatSession.user_id == user_id,
    )

    if lock:
        query = query.with_for_update()

    session = db.scalar(query)

    if session is None:
        raise HTTPException(
            status_code=404,
            detail="Conversation not found",
        )

    if session.repository_id is not None:
        require_repository(
            db,
            workspace_id,
            session.repository_id,
        )

    return session


def create_chat(db, workspace_id, user_id, payload):
    require_workspace(
        db,
        workspace_id,
        user_id,
        lock=True,
    )

    if payload.repository_id is not None:
        require_repository(
            db,
            workspace_id,
            payload.repository_id,
        )

    count = db.scalar(
        select(func.count(ChatSession.id)).where(
            ChatSession.workspace_id == workspace_id,
            ChatSession.user_id == user_id,
        )
    )

    if count >= MAX_SESSIONS:
        raise HTTPException(
            status_code=409,
            detail="Conversation limit reached",
        )

    session = ChatSession(
        workspace_id=workspace_id,
        repository_id=payload.repository_id,
        user_id=user_id,
        title=payload.title,
    )

    db.add(session)
    db.commit()
    db.refresh(session)

    return serialize_session(session)


def list_chats(db, workspace_id, user_id):
    require_workspace(db, workspace_id, user_id)

    sessions = db.scalars(
        select(ChatSession)
        .where(
            ChatSession.workspace_id == workspace_id,
            ChatSession.user_id == user_id,
        )
        .order_by(
            ChatSession.updated_at.desc(),
            ChatSession.id,
        )
        .limit(MAX_SESSIONS)
    ).all()

    return [serialize_session(item) for item in sessions]


def get_chat(db, workspace_id, user_id, session_id):
    session = require_chat(
        db,
        workspace_id,
        user_id,
        session_id,
    )

    messages = db.scalars(
        select(ChatMessage)
        .where(ChatMessage.session_id == session.id)
        .order_by(ChatMessage.position)
        .limit(MAX_MESSAGES)
    ).all()

    return {
        **serialize_session(session),
        "messages": [serialize_message(item) for item in messages],
    }


def rename_chat(
    db,
    workspace_id,
    user_id,
    session_id,
    payload,
):
    session = require_chat(
        db,
        workspace_id,
        user_id,
        session_id,
        lock=True,
    )

    session.title = payload.title
    db.commit()
    db.refresh(session)

    return serialize_session(session)


def delete_chat(db, workspace_id, user_id, session_id):
    session = require_chat(
        db,
        workspace_id,
        user_id,
        session_id,
        lock=True,
    )

    db.delete(session)
    db.commit()


message_slots = BoundedSemaphore(1)


def message_position(db, session_id):
    return db.scalar(
        select(func.coalesce(func.max(ChatMessage.position), 0)).where(
            ChatMessage.session_id == session_id
        )
    )


def generate_local(
    db,
    workspace_id,
    user_id,
    repository_id,
    question,
):
    if repository_id is None:
        normalized = question.lower().strip(" !?.")

        if normalized in {
            "hi",
            "hello",
            "hey",
            "good morning",
            "good afternoon",
            "good evening",
        }:
            answer = (
                "Hello! I am DevMind Assistant. "
                "Start a repository conversation to explore your codebase, "
                "inspect source references, and investigate engineering issues."
            )
        else:
            answer = (
                "General AI generation is not enabled in local mode. "
                "Create a repository conversation to retrieve relevant "
                "source code and verified repository evidence."
            )

        return {
            "answer": answer,
            "mode": "local",
            "api_calls": 0,
            "citations": [],
        }

    from backend.api.v1.lite import answer_question

    return answer_question(
        db,
        workspace_id,
        repository_id,
        user_id,
        question,
    )


def bounded_citations(result):
    citations = []

    for item in result.get("citations", [])[:8]:
        if not isinstance(item, dict):
            continue

        if item.get("source_verified") is not True:
            continue

        citations.append(
            {
                key: item[key]
                for key in (
                    "id",
                    "path",
                    "start_line",
                    "end_line",
                    "symbol",
                    "group",
                    "source_verified",
                    "source_fingerprint",
                    "relationship_location_verified",
                    "evidence_path",
                    "evidence_line",
                    "relationship",
                )
                if key in item
            }
        )

    return citations


def recent_history(db, session_id):
    messages = db.scalars(
        select(ChatMessage)
        .where(ChatMessage.session_id == session_id)
        .order_by(ChatMessage.position.desc())
        .limit(6)
    ).all()

    return [{"role": item.role, "content": item.content} for item in reversed(messages)]


def contextual_question(question, history):
    import re

    followup = re.search(
        r"\b(it|this|that|those|them|previous|above|same)\b"
        r"|^(and|why|how about|what about|explain more)\b",
        question.lower(),
    )

    if not followup:
        return question

    previous = next(
        (item["content"] for item in reversed(history) if item["role"] == "user"),
        "",
    )

    if not previous:
        return question

    return (question + " Previous question: " + previous)[:500]


def local_generation_metadata(result):
    metadata = {
        "mode": result.get("mode", "local"),
        "api_calls": result.get("api_calls", 0),
        "claim_verification": "not_performed",
    }

    for key in (
        "retrieval",
        "semantic_status",
        "semantic_reason",
        "semantic_used",
        "reasoning_intent",
        "citation_status",
        "citation_rejected",
        "dependency_status",
        "symbol_status",
        "scan_limited",
        "provider",
        "model",
        "duration_ms",
        "input_tokens",
        "output_tokens",
        "daily_remaining",
        "ai_status",
        "ai_attempted",
        "ai_credit_reserved",
        "cloud_policy_version",
        "context_bytes",
        "history_messages",
        "excluded_sources",
        "contextual_retrieval",
    ):
        value = result.get(key)

        if type(value) in (bool, int):
            metadata[key] = value
        elif isinstance(value, str):
            metadata[key] = value[:120]

    return metadata


def send_message(
    db,
    workspace_id,
    user_id,
    session_id,
    payload,
):
    session = require_chat(
        db,
        workspace_id,
        user_id,
        session_id,
    )

    repository_id = session.repository_id

    if not message_slots.acquire(blocking=False):
        raise HTTPException(
            status_code=429,
            detail="Assistant is busy",
            headers={"Retry-After": "5"},
        )

    try:
        before = message_position(db, session_id)

        if before + 2 > MAX_MESSAGES:
            raise HTTPException(
                status_code=409,
                detail="Conversation message limit reached",
            )

        history = recent_history(db, session_id)

        query = (
            contextual_question(
                payload.question,
                history,
            )
            if repository_id is not None
            else payload.question
        )

        db.rollback()

        result = generate_local(
            db,
            workspace_id,
            user_id,
            repository_id,
            query,
        )

        result["contextual_retrieval"] = query != payload.question

        if payload.allow_cloud:

            def revalidate():
                db.rollback()
                current = require_chat(
                    db,
                    workspace_id,
                    user_id,
                    session_id,
                )

                if current.repository_id != repository_id:
                    raise HTTPException(
                        status_code=409,
                        detail="Conversation context changed",
                    )

                if message_position(db, session_id) != before:
                    raise HTTPException(
                        status_code=409,
                        detail="Conversation changed",
                    )

            revalidate()

            result = enhance_assistant(
                db,
                repository_id,
                payload.question,
                history,
                result,
                revalidate=revalidate,
            )

        answer = result.get("answer")

        if not isinstance(answer, str) or not answer.strip():
            raise HTTPException(
                status_code=503,
                detail="Assistant response unavailable",
            )

        answer = answer.strip()

        if len(answer) > 16000:
            answer = answer[:15950] + " [Response truncated]"

        citations = bounded_citations(result)
        metadata = local_generation_metadata(result)

        db.rollback()

        session = require_chat(
            db,
            workspace_id,
            user_id,
            session_id,
            lock=True,
        )

        if session.repository_id != repository_id:
            raise HTTPException(
                status_code=409,
                detail="Conversation context changed",
            )

        if message_position(db, session_id) != before:
            raise HTTPException(
                status_code=409,
                detail="Conversation changed. Please retry.",
            )

        user_message = ChatMessage(
            session_id=session.id,
            position=before + 1,
            role="user",
            content=payload.question,
            citations=[],
            generation={},
        )

        assistant_message = ChatMessage(
            session_id=session.id,
            position=before + 2,
            role="assistant",
            content=answer,
            citations=citations,
            generation=metadata,
        )

        db.add_all([user_message, assistant_message])

        if before == 0 and session.title == "New conversation":
            session.title = payload.question[:80]

        session.updated_at = datetime.now(timezone.utc)

        db.flush()
        db.refresh(user_message)
        db.refresh(assistant_message)

        response = {
            "conversation": serialize_session(session),
            "messages": [
                serialize_message(user_message),
                serialize_message(assistant_message),
            ],
        }

        db.commit()

        return response

    except Exception:
        db.rollback()
        raise

    finally:
        message_slots.release()
