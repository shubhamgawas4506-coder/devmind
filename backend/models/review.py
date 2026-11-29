"""Persistent code review records and verified findings."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from backend.database.base import Base


class CodeReview(Base):
    __tablename__ = "code_reviews"

    __table_args__ = (
        CheckConstraint(
            "scope IN ('repository', 'files', 'diff')",
            name="valid_scope",
        ),
        CheckConstraint(
            "status IN ('completed', 'partial', 'unsupported', 'failed')",
            name="valid_status",
        ),
        CheckConstraint(
            "duration_ms >= 0",
            name="valid_duration",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)

    repository_id: Mapped[UUID] = mapped_column(
        ForeignKey("repositories.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )

    created_by: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )

    scope: Mapped[str] = mapped_column(String(20), nullable=False)

    status: Mapped[str] = mapped_column(String(20), nullable=False)

    source_hash: Mapped[str] = mapped_column(String(64), nullable=False)

    engine_version: Mapped[str] = mapped_column(String(20), nullable=False)

    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False)

    scope_details: Mapped[dict] = mapped_column(JSONB, nullable=False)

    summary: Mapped[dict] = mapped_column(JSONB, nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )


class ReviewFinding(Base):
    __tablename__ = "review_findings"

    __table_args__ = (
        UniqueConstraint("review_id", "fingerprint"),
        CheckConstraint(
            "start_line >= 1 AND end_line >= start_line",
            name="valid_lines",
        ),
        CheckConstraint(
            "severity IN ('critical', 'high', 'medium', 'low', 'info')",
            name="valid_severity",
        ),
        CheckConstraint(
            "confidence IN ('high', 'medium', 'low')",
            name="valid_confidence",
        ),
        CheckConstraint(
            "origin IN ('static', 'ai')",
            name="valid_origin",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)

    review_id: Mapped[UUID] = mapped_column(
        ForeignKey("code_reviews.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )

    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)

    source_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)

    path: Mapped[str] = mapped_column(String(1024), nullable=False)

    rule_id: Mapped[str] = mapped_column(String(100), nullable=False)

    category: Mapped[str] = mapped_column(String(30), nullable=False)

    severity: Mapped[str] = mapped_column(String(20), nullable=False)

    confidence: Mapped[str] = mapped_column(String(20), nullable=False)

    origin: Mapped[str] = mapped_column(String(20), nullable=False)

    start_line: Mapped[int] = mapped_column(Integer, nullable=False)

    end_line: Mapped[int] = mapped_column(Integer, nullable=False)

    message: Mapped[str] = mapped_column(Text, nullable=False)

    remediation: Mapped[str] = mapped_column(Text, nullable=False)

    cwe: Mapped[str | None] = mapped_column(String(32), nullable=True)
