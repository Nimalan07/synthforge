import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, BigInteger, DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class SynthesisRun(Base):
    __tablename__ = "synthesis_runs"

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True,
        default=uuid.uuid4,
    )
    dataset_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("dataset_versions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    algorithm: Mapped[str] = mapped_column(
        String(60),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        String(30),
        default="pending",
        nullable=False,
    )
    configuration: Mapped[dict] = mapped_column(
        JSON,
        nullable=False,
    )
    requested_rows: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
    )
    generated_rows: Mapped[int | None] = mapped_column(
        BigInteger,
        nullable=True,
    )
    artifact_key: Mapped[str | None] = mapped_column(
        String(500),
        unique=True,
        nullable=True,
    )
    artifact_format: Mapped[str | None] = mapped_column(
        String(20),
        nullable=True,
    )
    privacy_notice: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    run_metadata: Mapped[dict | None] = mapped_column(
        JSON,
        nullable=True,
    )
    error_message: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    dataset_version = relationship(
        "DatasetVersion",
        back_populates="synthesis_runs",
    )
    evaluation_runs = relationship(
        "EvaluationRun",
        back_populates="synthesis_run",
        cascade="all, delete-orphan",
        order_by="EvaluationRun.created_at.desc()",
    )
    utility_evaluation_runs = relationship(
        "UtilityEvaluationRun",
        back_populates="synthesis_run",
        cascade="all, delete-orphan",
        order_by="UtilityEvaluationRun.created_at.desc()",
    )
    privacy_evaluation_runs = relationship(
        "PrivacyEvaluationRun",
        back_populates="synthesis_run",
        cascade="all, delete-orphan",
        order_by="PrivacyEvaluationRun.created_at.desc()",
    )
