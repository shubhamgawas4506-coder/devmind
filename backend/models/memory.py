"""Repository-scoped engineering memory."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from backend.database.base import Base


class EngineeringMemory(Base):
    __tablename__ = "engineering_memories"

    __table_args__ = (
        CheckConstraint(
            "category IN ('decision', 'convention', 'issue', 'note')",
            name="valid_category",
        ),
        CheckConstraint(
            "char_length(title) BETWEEN 1 AND 150",
            name="valid_title",
        ),
        CheckConstraint(
            "char_length(content) BETWEEN 1 AND 4000",
            name="valid_content",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)

    repository_id: Mapped[UUID] = mapped_column(
        ForeignKey("repositories.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    created_by: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    category: Mapped[str] = mapped_column(String(20), nullable=False)
    title: Mapped[str] = mapped_column(String(150), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
