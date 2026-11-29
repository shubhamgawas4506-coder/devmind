from alembic import op
import sqlalchemy as sa

revision = "84b2d6e1c902"
down_revision = "82a1c9e4b701"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "repository_knowledge_chunks",
        sa.Column(
            "embedding",
            sa.LargeBinary(),
            nullable=True,
        ),
    )

    op.add_column(
        "repository_knowledge_chunks",
        sa.Column(
            "embedding_key",
            sa.String(64),
            nullable=True,
        ),
    )

    op.create_check_constraint(
        "ck_knowledge_embedding_size",
        "repository_knowledge_chunks",
        "embedding IS NULL OR "
        "octet_length(embedding) = 1536",
    )

    op.create_check_constraint(
        "ck_knowledge_embedding_pair",
        "repository_knowledge_chunks",
        "(embedding IS NULL) = "
        "(embedding_key IS NULL)",
    )


def downgrade():
    op.drop_constraint(
        "ck_knowledge_embedding_pair",
        "repository_knowledge_chunks",
        type_="check",
    )

    op.drop_constraint(
        "ck_knowledge_embedding_size",
        "repository_knowledge_chunks",
        type_="check",
    )

    op.drop_column(
        "repository_knowledge_chunks",
        "embedding_key",
    )

    op.drop_column(
        "repository_knowledge_chunks",
        "embedding",
    )
