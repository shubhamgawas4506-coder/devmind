"""Add private engineering memory.

Revision ID: b73e19d4c802
Revises: a61f9c3e820b
"""

import sqlalchemy as sa
from alembic import op

revision = "b73e19d4c802"
down_revision = "a61f9c3e820b"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "engineering_memories",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "repository_id",
            sa.Uuid(),
            sa.ForeignKey("repositories.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "created_by",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("category", sa.String(20), nullable=False),
        sa.Column("title", sa.String(150), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "category IN ('decision', 'convention', 'issue', 'note')",
            name="valid_category",
        ),
        sa.CheckConstraint(
            "char_length(title) BETWEEN 1 AND 150",
            name="valid_title",
        ),
        sa.CheckConstraint(
            "char_length(content) BETWEEN 1 AND 4000",
            name="valid_content",
        ),
    )

    op.create_index(
        "ix_engineering_memories_repository_id",
        "engineering_memories",
        ["repository_id"],
    )

    op.create_index(
        "ix_engineering_memories_created_by",
        "engineering_memories",
        ["created_by"],
    )


def downgrade():
    op.drop_table("engineering_memories")
