from alembic import op
import sqlalchemy as sa

revision = "82a1c9e4b701"
down_revision = "6a5d19b420ce"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "repository_knowledge_indexes",
        sa.Column(
            "repository_id",
            sa.Uuid(),
            sa.ForeignKey(
                "repositories.id",
                ondelete="CASCADE",
            ),
            primary_key=True,
        ),
        sa.Column("version", sa.String(20), nullable=False),
        sa.Column("source_hash", sa.String(64), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("file_count", sa.Integer(), nullable=False),
        sa.Column("indexed_files", sa.Integer(), nullable=False),
        sa.Column("chunk_count", sa.Integer(), nullable=False),
        sa.Column("indexed_bytes", sa.Integer(), nullable=False),
        sa.Column("limited_files", sa.Integer(), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column(
            "indexed_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )

    op.create_table(
        "repository_knowledge_chunks",
        sa.Column(
            "repository_id",
            sa.Uuid(),
            sa.ForeignKey(
                "repository_knowledge_indexes.repository_id",
                ondelete="CASCADE",
            ),
            primary_key=True,
        ),
        sa.Column(
            "chunk_id",
            sa.String(64),
            primary_key=True,
        ),
        sa.Column("path", sa.String(1024), nullable=False),
        sa.Column("language", sa.String(50), nullable=False),
        sa.Column("kind", sa.String(30), nullable=False),
        sa.Column("symbol", sa.Text(), nullable=False),
        sa.Column("start_line", sa.Integer(), nullable=False),
        sa.Column("end_line", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("source_hash", sa.String(64), nullable=False),
        sa.Column("truncated", sa.Boolean(), nullable=False),
    )


def downgrade():
    op.drop_table("repository_knowledge_chunks")
    op.drop_table("repository_knowledge_indexes")
