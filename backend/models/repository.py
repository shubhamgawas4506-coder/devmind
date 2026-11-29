from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from backend.database.base import Base


class Repository(Base):
    __tablename__ = "repositories"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)

    workspace_id: Mapped[UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )

    created_by: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )

    name: Mapped[str] = mapped_column(String(150), nullable=False)

    description: Mapped[str] = mapped_column(Text, default="", nullable=False)

    source_type: Mapped[str] = mapped_column(String(20), nullable=False)

    source_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)

    branch: Mapped[str | None] = mapped_column(String(255), nullable=True)

    status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False)

    file_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    total_lines: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)

    total_bytes: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )


class RepositoryFile(Base):
    __tablename__ = "repository_files"

    __table_args__ = (UniqueConstraint("repository_id", "path"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)

    repository_id: Mapped[UUID] = mapped_column(
        ForeignKey("repositories.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )

    path: Mapped[str] = mapped_column(String(1024), nullable=False)

    language: Mapped[str] = mapped_column(String(50), nullable=False)

    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)

    line_count: Mapped[int] = mapped_column(Integer, nullable=False)

    sha256: Mapped[str] = mapped_column(String(64), nullable=False)

    content: Mapped[str] = mapped_column(Text, nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
