from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from backend.database.base import Base


class RepositoryKnowledgeIndex(Base):
    __tablename__ = "repository_knowledge_indexes"

    repository_id: Mapped[UUID] = mapped_column(
        ForeignKey("repositories.id", ondelete="CASCADE"),
        primary_key=True,
    )

    version: Mapped[str] = mapped_column(String(20))
    source_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(20))
    file_count: Mapped[int] = mapped_column(Integer)
    indexed_files: Mapped[int] = mapped_column(Integer)
    chunk_count: Mapped[int] = mapped_column(Integer)
    indexed_bytes: Mapped[int] = mapped_column(Integer)
    limited_files: Mapped[int] = mapped_column(Integer)
    duration_ms: Mapped[int] = mapped_column(Integer)

    indexed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )


class RepositoryKnowledgeChunk(Base):
    __tablename__ = "repository_knowledge_chunks"

    repository_id: Mapped[UUID] = mapped_column(
        ForeignKey(
            "repository_knowledge_indexes.repository_id",
            ondelete="CASCADE",
        ),
        primary_key=True,
    )

    chunk_id: Mapped[str] = mapped_column(
        String(64),
        primary_key=True,
    )

    path: Mapped[str] = mapped_column(String(1024))
    language: Mapped[str] = mapped_column(String(50))
    kind: Mapped[str] = mapped_column(String(30))
    symbol: Mapped[str] = mapped_column(Text)
    start_line: Mapped[int] = mapped_column(Integer)
    end_line: Mapped[int] = mapped_column(Integer)
    content: Mapped[str] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(String(64))
    source_hash: Mapped[str] = mapped_column(String(64))
    truncated: Mapped[bool] = mapped_column(Boolean)

    embedding: Mapped[bytes | None] = mapped_column(
        LargeBinary,
        nullable=True,
        deferred=True,
    )

    embedding_key: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
    )
