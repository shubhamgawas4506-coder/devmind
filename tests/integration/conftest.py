from contextlib import ExitStack
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from backend.database.session import get_db, get_session_factory
from backend.main import create_app
from backend.models.user import User
from backend.models.workspace import Workspace
from backend.security.rate_limit import auth_limiter


def csrf(client):
    return {"X-CSRF-Token": client.cookies.get("devmind_csrf")}


@pytest.fixture
def accounts():
    factory = get_session_factory(testing=True)
    application = create_app()
    emails = []

    def override():
        with factory() as db:
            try:
                yield db
            except Exception:
                db.rollback()
                raise

    application.dependency_overrides[get_db] = override

    with auth_limiter.lock:
        auth_limiter.events.clear()

    try:
        with ExitStack() as stack:
            clients = []

            for role in ("owner", "member", "outsider"):
                client = stack.enter_context(TestClient(application))

                email = f"repo-{role}-{uuid4().hex}@example.com"

                emails.append(email)

                response = client.post(
                    "/api/v1/auth/register",
                    json={
                        "email": email,
                        "display_name": role,
                        "password": "RepositoryTestPassword123!",
                    },
                )

                assert response.status_code == 201
                clients.append(client)

            owner, member, outsider = clients

            response = owner.post(
                "/api/v1/workspaces",
                headers=csrf(owner),
                json={"name": "Repository Testing"},
            )

            assert response.status_code == 201

            workspace = response.json()["id"]

            response = owner.post(
                f"/api/v1/workspaces/{workspace}/members",
                headers=csrf(owner),
                json={
                    "email": emails[1],
                    "role": "member",
                },
            )

            assert response.status_code == 201

            yield owner, member, outsider, workspace

    finally:
        application.dependency_overrides.clear()

        with factory() as db:
            users = select(User.id).where(User.email.in_(emails))

            db.execute(delete(Workspace).where(Workspace.created_by.in_(users)))

            db.execute(delete(User).where(User.email.in_(emails)))

            db.commit()

        with auth_limiter.lock:
            auth_limiter.events.clear()
