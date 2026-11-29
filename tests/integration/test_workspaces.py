from contextlib import ExitStack
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

from backend.database.session import get_db, get_session_factory
from backend.main import create_app
from backend.models import User, Workspace
from backend.security.rate_limit import auth_limiter

BASE = "/api/v1/workspaces"


def csrf(client):
    return {"X-CSRF-Token": client.cookies.get("devmind_csrf")}


@pytest.fixture
def accounts():
    factory = get_session_factory(testing=True)
    app = create_app()
    emails = []

    def override_db():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = override_db

    with auth_limiter.lock:
        auth_limiter.events.clear()

    try:
        with ExitStack() as stack:
            clients = []

            for index in range(3):
                client = stack.enter_context(TestClient(app))

                email = f"workspace-{uuid4().hex}@example.com"
                emails.append(email)

                response = client.post(
                    "/api/v1/auth/register",
                    json={
                        "email": email,
                        "display_name": f"Test User {index}",
                        "password": "Workspace-test-password-2026",
                    },
                )

                assert response.status_code == 201

                clients.append((client, response.json()["user"]))

            yield clients
    finally:
        with factory() as db:
            from sqlalchemy import select

            user_ids = select(User.id).where(User.email.in_(emails))

            db.execute(delete(Workspace).where(Workspace.created_by.in_(user_ids)))

            db.execute(delete(User).where(User.email.in_(emails)))

            db.commit()

        app.dependency_overrides.clear()


def create(client):
    response = client.post(
        BASE,
        json={
            "name": "Engineering Workspace",
            "description": "Integration test",
        },
        headers=csrf(client),
    )

    assert response.status_code == 201

    return response.json()


def add(owner, workspace, user, role):
    return owner.post(
        f"{BASE}/{workspace['id']}/members",
        json={"email": user["email"], "role": role},
        headers=csrf(owner),
    )


def test_create_workspace(accounts):
    owner, user = accounts[0]

    workspace = create(owner)

    assert workspace["role"] == "owner"
    assert workspace["created_by"] == user["id"]


def test_workspace_list_isolation(accounts):
    owner, _ = accounts[0]
    outsider, _ = accounts[1]

    workspace = create(owner)

    assert any(item["id"] == workspace["id"] for item in owner.get(BASE).json())

    assert outsider.get(BASE).json() == []


def test_outsider_cannot_read_workspace(accounts):
    owner, _ = accounts[0]
    outsider, _ = accounts[1]

    workspace = create(owner)

    assert outsider.get(f"{BASE}/{workspace['id']}").status_code == 404


def test_workspace_requires_csrf(accounts):
    owner, _ = accounts[0]

    response = owner.post(BASE, json={"name": "Blocked Workspace"})

    assert response.status_code == 403


def test_workspace_name_validation(accounts):
    owner, _ = accounts[0]

    response = owner.post(
        BASE,
        json={"name": "   "},
        headers=csrf(owner),
    )

    assert response.status_code == 422


def test_owner_can_update_workspace(accounts):
    owner, _ = accounts[0]
    workspace = create(owner)

    response = owner.patch(
        f"{BASE}/{workspace['id']}",
        json={"name": "Updated Workspace"},
        headers=csrf(owner),
    )

    assert response.status_code == 200
    assert response.json()["name"] == "Updated Workspace"


def test_owner_can_delete_workspace(accounts):
    owner, _ = accounts[0]
    workspace = create(owner)

    url = f"{BASE}/{workspace['id']}"

    assert owner.delete(url, headers=csrf(owner)).status_code == 200

    assert owner.get(url).status_code == 404


def test_add_member(accounts):
    owner, _ = accounts[0]
    member, user = accounts[1]

    workspace = create(owner)

    assert add(owner, workspace, user, "member").status_code == 201

    response = member.get(f"{BASE}/{workspace['id']}")

    assert response.status_code == 200
    assert response.json()["role"] == "member"


def test_duplicate_member(accounts):
    owner, _ = accounts[0]
    _, user = accounts[1]

    workspace = create(owner)

    assert add(owner, workspace, user, "member").status_code == 201

    assert add(owner, workspace, user, "member").status_code == 409


@pytest.mark.parametrize("role", ["member", "viewer"])
def test_read_only_workspace_roles(accounts, role):
    owner, _ = accounts[0]
    member, user = accounts[1]

    workspace = create(owner)
    url = f"{BASE}/{workspace['id']}"

    assert add(owner, workspace, user, role).status_code == 201

    assert member.get(url).status_code == 200

    assert (
        member.patch(
            url,
            json={"name": "Unauthorized"},
            headers=csrf(member),
        ).status_code
        == 403
    )

    assert member.delete(url, headers=csrf(member)).status_code == 403

    assert member.get(f"{url}/members").status_code == 403


def test_admin_can_update_but_not_delete(accounts):
    owner, _ = accounts[0]
    admin, user = accounts[1]

    workspace = create(owner)
    url = f"{BASE}/{workspace['id']}"

    assert add(owner, workspace, user, "admin").status_code == 201

    assert (
        admin.patch(
            url,
            json={"name": "Admin Update"},
            headers=csrf(admin),
        ).status_code
        == 200
    )

    assert admin.delete(url, headers=csrf(admin)).status_code == 403


def test_admin_cannot_assign_admin(accounts):
    owner, _ = accounts[0]
    admin, user = accounts[1]
    _, target = accounts[2]

    workspace = create(owner)

    assert add(owner, workspace, user, "admin").status_code == 201

    assert add(admin, workspace, target, "admin").status_code == 403

    assert add(admin, workspace, target, "member").status_code == 201


def test_owner_cannot_be_removed(accounts):
    owner, user = accounts[0]

    workspace = create(owner)

    response = owner.delete(
        f"{BASE}/{workspace['id']}/members/{user['id']}",
        headers=csrf(owner),
    )

    assert response.status_code == 403


def test_owner_cannot_be_demoted(accounts):
    owner, user = accounts[0]

    workspace = create(owner)

    response = owner.patch(
        f"{BASE}/{workspace['id']}/members/{user['id']}",
        json={"role": "viewer"},
        headers=csrf(owner),
    )

    assert response.status_code == 403


def test_owner_role_cannot_be_assigned(accounts):
    owner, _ = accounts[0]
    _, user = accounts[1]

    workspace = create(owner)

    assert add(owner, workspace, user, "owner").status_code == 422


def test_member_role_update(accounts):
    owner, _ = accounts[0]
    member, user = accounts[1]

    workspace = create(owner)

    assert add(owner, workspace, user, "member").status_code == 201

    response = owner.patch(
        f"{BASE}/{workspace['id']}/members/{user['id']}",
        json={"role": "viewer"},
        headers=csrf(owner),
    )

    assert response.status_code == 200
    assert response.json()["role"] == "viewer"

    assert member.get(f"{BASE}/{workspace['id']}").json()["role"] == "viewer"


def test_removed_member_loses_access(accounts):
    owner, _ = accounts[0]
    member, user = accounts[1]

    workspace = create(owner)

    assert add(owner, workspace, user, "member").status_code == 201

    response = owner.delete(
        f"{BASE}/{workspace['id']}/members/{user['id']}",
        headers=csrf(owner),
    )

    assert response.status_code == 200

    assert member.get(f"{BASE}/{workspace['id']}").status_code == 404


def test_admin_cannot_remove_other_admin(accounts):
    owner, _ = accounts[0]
    admin, user = accounts[1]
    _, target = accounts[2]

    workspace = create(owner)

    assert add(owner, workspace, user, "admin").status_code == 201

    assert add(owner, workspace, target, "admin").status_code == 201

    response = admin.delete(
        f"{BASE}/{workspace['id']}/members/{target['id']}",
        headers=csrf(admin),
    )

    assert response.status_code == 403


def test_member_cannot_add_members(accounts):
    owner, _ = accounts[0]
    member, user = accounts[1]
    _, target = accounts[2]

    workspace = create(owner)

    assert add(owner, workspace, user, "member").status_code == 201

    assert add(member, workspace, target, "viewer").status_code == 403


def test_unauthenticated_workspace_access(accounts):
    client, _ = accounts[0]
    client.cookies.clear()

    assert client.get(BASE).status_code == 401


def test_member_listing(accounts):
    owner, _ = accounts[0]
    _, user = accounts[1]

    workspace = create(owner)

    assert add(owner, workspace, user, "member").status_code == 201

    response = owner.get(f"{BASE}/{workspace['id']}/members")

    assert response.status_code == 200
    assert len(response.json()) == 2
