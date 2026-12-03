import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class DatasetVersion(Base):
    __tablename__ = "dataset_versions"
    __table_args__ = (
        UniqueConstraint(
            "dataset_id",
            "version_number",
            name="uq_dataset_version_number",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True,
        default=uuid.uuid4,
    )
    dataset_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("datasets.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    version_number: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )
    original_filename: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )
    storage_key: Mapped[str] = mapped_column(
        String(500),
        unique=True,
        nullable=False,
    )
    file_format: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )
    file_size_bytes: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
    )
    sha256_hash: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
    )
    row_count: Mapped[int] = mapped_column(
        BigInteger,
        nullable=False,
    )
    column_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    dataset = relationship(
        "Dataset",
        back_populates="versions",
    )
    profiling_runs = relationship(
        "ProfilingRun",
        back_populates="dataset_version",
        cascade="all, delete-orphan",
        order_by="ProfilingRun.created_at.desc()",
    )
    preprocessing_runs = relationship(
        "PreprocessingRun",
        back_populates="dataset_version",
        cascade="all, delete-orphan",
        order_by="PreprocessingRun.created_at.desc()",
    )
    synthesis_runs = relationship(
        "SynthesisRun",
        back_populates="dataset_version",
        cascade="all, delete-orphan",
        order_by="SynthesisRun.created_at.desc()",
    )
    dp_synthesis_runs = relationship(
        "DPSynthesisRun",
        back_populates="dataset_version",
        cascade="all, delete-orphan",
        order_by="DPSynthesisRun.created_at.desc()",
    )
