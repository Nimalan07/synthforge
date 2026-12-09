import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, BigInteger, DateTime, Float, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class DPSynthesisRun(Base):
    __tablename__ = "dp_synthesis_runs"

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
        default="dp_vae",
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        String(30),
        default="pending",
        nullable=False,
    )
    dp_status: Mapped[str] = mapped_column(
        String(30),
        default="experimental",
        nullable=False,
    )
    configuration: Mapped[dict] = mapped_column(
        JSON,
        nullable=False,
    )
    requested_epsilon: Mapped[float] = mapped_column(Float, nullable=False)
    achieved_epsilon: Mapped[float | None] = mapped_column(Float, nullable=True)
    delta: Mapped[float] = mapped_column(Float, nullable=False)
    noise_multiplier: Mapped[float | None] = mapped_column(Float, nullable=True)
    max_grad_norm: Mapped[float] = mapped_column(Float, nullable=False)
    training_steps: Mapped[int | None] = mapped_column(Integer, nullable=True)
    requested_rows: Mapped[int] = mapped_column(BigInteger, nullable=False)
    generated_rows: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    artifact_key: Mapped[str | None] = mapped_column(
        String(500),
        unique=True,
        nullable=True,
    )
    artifact_format: Mapped[str | None] = mapped_column(String(20), nullable=True)
    accountant_metadata: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    assumptions: Mapped[list | None] = mapped_column(JSON, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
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
    idempotency_key: Mapped[str | None] = mapped_column(
        String(128),
        nullable=True,
    )

    __table_args__ = (
        Index(
            "uq_dp_runs_version_idempotency_key",
            "dataset_version_id",
            "idempotency_key",
            unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
        ),
    )

    dataset_version = relationship(
        "DatasetVersion",
        back_populates="dp_synthesis_runs",
    )
