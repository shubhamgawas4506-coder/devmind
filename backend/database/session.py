from functools import lru_cache

from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from backend.core.config import settings


def validate_database_url(value: str, testing: bool = False):
    if not value:
        raise RuntimeError("Database URL is not configured")

    url = make_url(value)

    if url.get_backend_name() != "postgresql":
        raise RuntimeError("PostgreSQL is required")

    if testing:
        if url.database != "devmind_v1_test":
            raise RuntimeError("Unsafe test database")
        if url.username != "devmind_v1_test_app":
            raise RuntimeError("Unsafe test database user")
    else:
        if (
            not url.database
            or not url.username
            or url.database.lower().endswith("_test")
            or url.username.lower().endswith("_test_app")
        ):
            raise RuntimeError("Unsafe application database identity")

        if settings.app_env == "production":
            expected_database = settings.production_database_name
            expected_user = settings.production_database_user

            if not expected_database or not expected_user:
                raise RuntimeError("Production database identity is required")

            if url.database != expected_database:
                raise RuntimeError("Unexpected production database")

            if url.username != expected_user:
                raise RuntimeError("Unexpected production database user")

            url = url.set(drivername="postgresql+psycopg")
        else:
            if url.database != "devmind_v1":
                raise RuntimeError("Unsafe application database")

            if url.username != "devmind_v1_app":
                raise RuntimeError("Unsafe application database user")

    return url


@lru_cache(maxsize=2)
def get_engine(testing: bool = False):
    value = (
        settings.test_database_url.get_secret_value()
        if testing
        else settings.database_url.get_secret_value()
    )

    url = validate_database_url(value, testing)

    return create_engine(
        url,
        pool_pre_ping=True,
        pool_size=3,
        max_overflow=2,
        pool_timeout=15,
        pool_recycle=1800,
        hide_parameters=True,
        connect_args={"connect_timeout": 5},
    )


@lru_cache(maxsize=2)
def get_session_factory(testing: bool = False):
    return sessionmaker(
        bind=get_engine(testing),
        class_=Session,
        autoflush=False,
        expire_on_commit=False,
    )


def get_db():
    factory = get_session_factory(testing=settings.app_env == "testing")

    with factory() as session:
        try:
            yield session
        except Exception:
            session.rollback()
            raise
