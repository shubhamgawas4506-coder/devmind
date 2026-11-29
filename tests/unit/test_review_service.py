from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi import HTTPException

from backend.schemas.review import ReviewRequest
from backend.services import review_service as service


def test_selected_source_missing():
    db = Mock()
    db.execute.return_value.all.return_value = [
        ("main.py", "pass"),
    ]

    with pytest.raises(HTTPException) as error:
        service.load_sources(
            db,
            uuid4(),
            ReviewRequest(
                scope="files",
                paths=["foreign.py"],
            ),
        )

    assert error.value.status_code == 404


def test_empty_repository():
    db = Mock()
    db.execute.return_value.all.return_value = []

    with pytest.raises(HTTPException) as error:
        service.load_sources(
            db,
            uuid4(),
            ReviewRequest(),
        )

    assert error.value.status_code == 422


def test_selected_source_query():
    db = Mock()
    db.execute.return_value.all.return_value = [
        ("main.py", "pass"),
    ]

    result = service.load_sources(
        db,
        uuid4(),
        ReviewRequest(
            scope="files",
            paths=["main.py"],
        ),
    )

    assert result == {"main.py": "pass"}

    query = str(db.execute.call_args.args[0])

    assert "repository_files.repository_id" in query
    assert "repository_files.path IN" in query


def test_read_authorization(monkeypatch):
    workspace = Mock()
    repository = Mock()

    monkeypatch.setattr(service, "require_workspace", workspace)
    monkeypatch.setattr(service, "require_repository", repository)

    db = Mock()
    workspace_id, repository_id, user_id = (uuid4(), uuid4(), uuid4())

    service.authorize(db, workspace_id, repository_id, user_id)

    workspace.assert_called_once_with(db, workspace_id, user_id, None)

    repository.assert_called_once_with(db, workspace_id, repository_id)


def test_write_authorization(monkeypatch):
    workspace = Mock()

    monkeypatch.setattr(service, "require_workspace", workspace)
    monkeypatch.setattr(service, "require_repository", Mock())

    service.authorize(
        Mock(),
        uuid4(),
        uuid4(),
        uuid4(),
        write=True,
    )

    assert workspace.call_args.args[3] == {"owner", "admin", "member"}


def test_denied_access_stops_review(monkeypatch):
    monkeypatch.setattr(
        service,
        "authorize",
        Mock(side_effect=HTTPException(status_code=403)),
    )

    db = Mock()

    with pytest.raises(HTTPException) as error:
        service.run_review(
            db,
            uuid4(),
            uuid4(),
            uuid4(),
            ReviewRequest(),
        )

    assert error.value.status_code == 403
    db.execute.assert_not_called()
    db.commit.assert_not_called()


def test_foreign_review_lookup(monkeypatch):
    monkeypatch.setattr(service, "authorize", Mock())

    db = Mock()
    db.scalar.return_value = None

    with pytest.raises(HTTPException) as error:
        service.get_review(
            db,
            uuid4(),
            uuid4(),
            uuid4(),
            uuid4(),
        )

    assert error.value.status_code == 404

    query = str(db.scalar.call_args.args[0])

    assert "code_reviews.repository_id" in query
    assert "code_reviews.id" in query


def test_empty_history(monkeypatch):
    monkeypatch.setattr(service, "authorize", Mock())

    db = Mock()
    db.scalars.return_value.all.return_value = []

    assert service.list_reviews(db, uuid4(), uuid4(), uuid4()) == []


def test_changed_source_blocks_persistence(monkeypatch):
    monkeypatch.setattr(service, "authorize", Mock())
    monkeypatch.setattr(service, "require_workspace", Mock())

    monkeypatch.setattr(
        service,
        "load_sources",
        Mock(
            side_effect=[
                {"main.py": "pass"},
                {"main.py": "print(1)"},
            ]
        ),
    )

    monkeypatch.setattr(
        service,
        "review_sources",
        Mock(
            return_value={
                "source_hash": service.source_snapshot({"main.py": "pass"}),
            }
        ),
    )

    db = Mock()
    db.scalar.return_value = SimpleNamespace(id=uuid4())

    with pytest.raises(HTTPException) as error:
        service.run_review(
            db,
            uuid4(),
            uuid4(),
            uuid4(),
            ReviewRequest(),
        )

    assert error.value.status_code == 409
    db.add.assert_not_called()
    db.commit.assert_not_called()


def test_review_routes_registered(client):
    schema = client.get("/docs")

    assert schema.status_code == 200

    response = client.get("/openapi.json")
    assert response.status_code == 200

    paths = response.json()["paths"]

    base = "/api/v1/workspaces/{workspace_id}/repositories/{repository_id}/reviews"

    assert "get" in paths[base]
    assert "post" in paths[base]
    assert "get" in paths[base + "/{review_id}"]


@pytest.mark.parametrize("method", ["get", "post"])
def test_unauthenticated_review_api(client, method):
    url = f"/api/v1/workspaces/{uuid4()}/repositories/{uuid4()}/reviews"

    if method == "post":
        response = client.post(
            url,
            json={"scope": "repository"},
        )
    else:
        response = client.get(url)

    assert response.status_code == 401
