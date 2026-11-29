import pytest
from sqlalchemy import inspect, text

from backend.database.session import (
    get_engine,
    validate_database_url,
)


def test_database_connection():
    with get_engine(testing=True).connect() as conn:
        result = conn.execute(text("SELECT current_database(), current_user")).one()

    assert result[0] == "devmind_v1_test"
    assert result[1] == "devmind_v1_test_app"


def test_required_tables():
    tables = set(inspect(get_engine(testing=True)).get_table_names())

    assert {
        "users",
        "user_sessions",
        "workspaces",
        "workspace_members",
        "alembic_version",
    }.issubset(tables)


def test_test_database_guard():
    with pytest.raises(RuntimeError):
        validate_database_url(
            "postgresql+psycopg://postgres@localhost/devmind_v1",
            testing=True,
        )


def test_test_user_guard():
    with pytest.raises(RuntimeError):
        validate_database_url(
            "postgresql+psycopg://postgres@localhost/devmind_v1_test",
            testing=True,
        )


def test_application_database_guard():
    with pytest.raises(RuntimeError):
        validate_database_url(
            "postgresql+psycopg://devmind_v1_test_app@localhost/devmind_v1_test"
        )


def test_workspace_membership_constraints():
    inspector = inspect(get_engine(testing=True))

    constraints = inspector.get_unique_constraints("workspace_members")

    assert any(
        set(item["column_names"]) == {"workspace_id", "user_id"} for item in constraints
    )


def test_cross_database_access_denied():
    with get_engine(testing=True).connect() as conn:
        allowed = conn.execute(
            text("SELECT has_database_privilege(current_user, 'devmind_v1', 'CONNECT')")
        ).scalar_one()

    assert allowed is False
