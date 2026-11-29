import pytest

from backend.core.config import settings
from backend.database.session import validate_database_url


def configure(monkeypatch):
    monkeypatch.setattr(settings, "app_env", "production")
    monkeypatch.setattr(settings, "production_database_name", "render_devmind")
    monkeypatch.setattr(settings, "production_database_user", "render_owner")


def test_render_database(monkeypatch):
    configure(monkeypatch)

    url = validate_database_url(
        "postgresql://render_owner:example@localhost/render_devmind"
    )

    assert url.database == "render_devmind"
    assert url.drivername == "postgresql+psycopg"


@pytest.mark.parametrize(
    "value",
    [
        "postgresql://render_owner:example@localhost/wrong_database",
        "postgresql://wrong_user:example@localhost/render_devmind",
        "postgresql://devmind_v1_test_app:example@localhost/devmind_v1_test",
    ],
)
def test_wrong_production_identity(monkeypatch, value):
    configure(monkeypatch)

    with pytest.raises(RuntimeError):
        validate_database_url(value)


def test_missing_production_identity(monkeypatch):
    configure(monkeypatch)
    monkeypatch.setattr(settings, "production_database_name", "")

    with pytest.raises(RuntimeError):
        validate_database_url(
            "postgresql://render_owner:example@localhost/render_devmind"
        )


def test_test_database_isolation(monkeypatch):
    configure(monkeypatch)

    url = validate_database_url(
        "postgresql+psycopg://devmind_v1_test_app:example@localhost/devmind_v1_test",
        testing=True,
    )

    assert url.database == "devmind_v1_test"
