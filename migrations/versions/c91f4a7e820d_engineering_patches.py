"""Persistent engineering patches."""

import sqlalchemy as sa
from alembic import op

revision = "c91f4a7e820d"
down_revision = "b73e19d4c802"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "engineering_patches",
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
        sa.Column(
            "file_id",
            sa.Uuid(),
            sa.ForeignKey("repository_files.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("path", sa.Text(), nullable=False),
        sa.Column("original_hash", sa.String(64), nullable=False),
        sa.Column("modified", sa.Text(), nullable=False),
        sa.Column("validation", sa.String(20), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )

    op.create_index(
        "ix_engineering_patches_repository_id",
        "engineering_patches",
        ["repository_id"],
    )

    op.create_index(
        "ix_engineering_patches_created_by",
        "engineering_patches",
        ["created_by"],
    )


def downgrade():
    op.drop_table("engineering_patches")
