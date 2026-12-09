import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, DateTime, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class BackgroundJob(Base):
    __tablename__ = "background_jobs"

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True,
        default=uuid.uuid4,
    )
    celery_task_id: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
        index=True,
    )
    job_type: Mapped[str] = mapped_column(
        String(40),
        nullable=False,
        index=True,
    )
    evaluation_type: Mapped[str | None] = mapped_column(
        String(40),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(
        String(30),
        default="queued",
        nullable=False,
        index=True,
    )
    progress: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )
    current_stage: Mapped[str | None] = mapped_column(
        String(60),
        default="queued",
        nullable=True,
    )
    retry_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )
    idempotency_key: Mapped[str | None] = mapped_column(
        String(128),
        nullable=True,
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("organizations.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("projects.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    dataset_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("datasets.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    dataset_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("dataset_versions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    synthesis_run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("synthesis_runs.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    dp_synthesis_run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("dp_synthesis_runs.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    evaluation_run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("evaluation_runs.id", ondelete="SET NULL"),
        nullable=True,
    )
    utility_evaluation_run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("utility_evaluation_runs.id", ondelete="SET NULL"),
        nullable=True,
    )
    privacy_evaluation_run_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("privacy_evaluation_runs.id", ondelete="SET NULL"),
        nullable=True,
    )
    configuration: Mapped[dict | None] = mapped_column(
        JSON,
        nullable=True,
    )
    result_summary: Mapped[dict | None] = mapped_column(
        JSON,
        nullable=True,
    )
    error_message: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    last_heartbeat_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        index=True,
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    __table_args__ = (
        Index(
            "uq_bg_jobs_org_op_idempotency_key",
            "organization_id",
            "job_type",
            "idempotency_key",
            unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
        ),
    )

    user = relationship("User")
    project = relationship("Project")
    dataset = relationship("Dataset")
    dataset_version = relationship("DatasetVersion")
    synthesis_run = relationship("SynthesisRun")
    dp_synthesis_run = relationship("DPSynthesisRun")
    evaluation_run = relationship("EvaluationRun")
    utility_evaluation_run = relationship("UtilityEvaluationRun")
    privacy_evaluation_run = relationship("PrivacyEvaluationRun")
