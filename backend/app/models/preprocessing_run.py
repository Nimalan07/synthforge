import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, BigInteger, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class PreprocessingRun(Base):
    __tablename__ = "preprocessing_runs"

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True,
        default=uuid.uuid4,
    )
    dataset_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("dataset_versions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    status: Mapped[str] = mapped_column(
        String(30),
        default="pending",
        nullable=False,
    )
    config: Mapped[dict] = mapped_column(
        JSON,
        nullable=False,
    )
    report: Mapped[dict | None] = mapped_column(
        JSON,
        nullable=True,
    )
    output_storage_key: Mapped[str | None] = mapped_column(
        String(500),
        unique=True,
        nullable=True,
    )
    output_format: Mapped[str | None] = mapped_column(
        String(20),
        nullable=True,
    )
    output_file_size_bytes: Mapped[int | None] = mapped_column(
        BigInteger,
        nullable=True,
    )
    row_count: Mapped[int | None] = mapped_column(
        BigInteger,
        nullable=True,
    )
    column_count: Mapped[int | None] = mapped_column(
        Integer,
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
        back_populates="preprocessing_runs",
    )
