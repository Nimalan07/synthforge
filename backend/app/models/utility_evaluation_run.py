import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, DateTime, Float, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class UtilityEvaluationRun(Base):
    __tablename__ = "utility_evaluation_runs"

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True,
        default=uuid.uuid4,
    )
    synthesis_run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("synthesis_runs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    target_column: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )
    task_type: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
    )
    model_family: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        String(30),
        default="pending",
        nullable=False,
    )
    utility_score: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )
    tstr_to_trtr_ratio: Mapped[float | None] = mapped_column(
        Float,
        nullable=True,
    )
    results: Mapped[dict | None] = mapped_column(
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

    synthesis_run = relationship(
        "SynthesisRun",
        back_populates="utility_evaluation_runs",
    )
