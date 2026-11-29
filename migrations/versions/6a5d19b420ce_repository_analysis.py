"""Persistent repository intelligence.

Revision ID: 6a5d19b420ce
Revises: 51b45139669b
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "6a5d19b420ce"
down_revision = "51b45139669b"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "repository_analyses",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("repository_id", sa.Uuid(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column(
            "engine_version",
            sa.String(20),
            nullable=False,
        ),
        sa.Column(
            "duration_ms",
            sa.Integer(),
            nullable=False,
        ),
        sa.Column(
            "summary",
            postgresql.JSONB(),
            nullable=False,
        ),
        sa.Column(
            "result",
            postgresql.JSONB(),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(
            ["repository_id"],
            ["repositories.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            ondelete="RESTRICT",
        ),
    )

    op.create_index(
        "ix_repository_analyses_repository_id",
        "repository_analyses",
        ["repository_id"],
    )


def downgrade():
    op.drop_index(
        "ix_repository_analyses_repository_id",
        table_name="repository_analyses",
    )

    op.drop_table("repository_analyses")
