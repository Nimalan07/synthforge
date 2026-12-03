import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class PrivacyEvaluationRun(Base):
    __tablename__ = "privacy_evaluation_runs"

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True,
        default=uuid.uuid4,
    )
    synthesis_run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("synthesis_runs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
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
    risk_indicators: Mapped[dict | None] = mapped_column(
        JSON,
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
        back_populates="privacy_evaluation_runs",
    )
