from alembic import context

from backend.core.config import settings
from backend.database.base import Base
from backend.database.session import get_engine
import backend.models  # noqa: F401

target_metadata = Base.metadata

testing = (
    context.get_x_argument(as_dictionary=True).get("testing")
    == "true"
)


def run_migrations():
    if context.is_offline_mode():
        raise RuntimeError("Offline migrations are not enabled")

    if not testing and settings.app_env == "testing":
        raise RuntimeError("Explicit test migration flag required")

    engine = get_engine(testing=testing)

    with engine.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
        )

        with context.begin_transaction():
            context.run_migrations()


run_migrations()
