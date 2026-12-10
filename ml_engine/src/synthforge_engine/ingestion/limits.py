"""Shared dataset resource limits enforced at both upload inspection and ML loading."""

from dataclasses import dataclass
import os
from pathlib import Path

DEFAULT_MAX_UPLOAD_SIZE_MB = 100
DEFAULT_MAX_DATASET_ROWS = 1_000_000
DEFAULT_MAX_DATASET_COLUMNS = 500
DEFAULT_MAX_PARQUET_UNCOMPRESSED_MB = 512
DEFAULT_MAX_PARQUET_UNCOMPRESSED_BYTES = DEFAULT_MAX_PARQUET_UNCOMPRESSED_MB * 1024 * 1024
DEFAULT_MAX_DATASET_CELLS = 25_000_000
DEFAULT_MAX_CSV_FIELD_SIZE_BYTES = 1024 * 1024  # 1 MiB


def _read_positive_int_env(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw.strip())
    except ValueError as exc:
        raise ValueError(f"{name} must be a positive integer") from exc
    if value <= 0:
        raise ValueError(f"{name} must be a positive integer")
    return value


@dataclass(frozen=True)
class DatasetResourceLimits:
    max_rows: int
    max_columns: int
    max_parquet_uncompressed_mb: int
    max_cells: int
    max_csv_field_size_bytes: int

    @property
    def max_parquet_uncompressed_bytes(self) -> int:
        return self.max_parquet_uncompressed_mb * 1024 * 1024


def get_dataset_resource_limits() -> DatasetResourceLimits:
    """Read shared dataset resource limits from environment variables."""
    return DatasetResourceLimits(
        max_rows=_read_positive_int_env("MAX_DATASET_ROWS", DEFAULT_MAX_DATASET_ROWS),
        max_columns=_read_positive_int_env(
            "MAX_DATASET_COLUMNS", DEFAULT_MAX_DATASET_COLUMNS
        ),
        max_parquet_uncompressed_mb=_read_positive_int_env(
            "MAX_PARQUET_UNCOMPRESSED_MB", DEFAULT_MAX_PARQUET_UNCOMPRESSED_MB
        ),
        max_cells=_read_positive_int_env(
            "MAX_DATASET_CELLS", DEFAULT_MAX_DATASET_CELLS
        ),
        max_csv_field_size_bytes=_read_positive_int_env(
            "MAX_CSV_FIELD_SIZE_BYTES", DEFAULT_MAX_CSV_FIELD_SIZE_BYTES
        ),
    )


def validate_csv_field_sizes(path: Path, max_field_bytes: int) -> None:
    """Stream-scan CSV bytes to reject fields exceeding max_field_bytes without global parser state."""
    if max_field_bytes <= 0:
        raise ValueError("max_field_bytes must be positive")

    in_quotes = False
    pending_quote = False
    field_bytes = 0

    with path.open("rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            for b in chunk:
                if in_quotes:
                    if pending_quote:
                        pending_quote = False
                        if b == 0x22:  # escaped quote ""
                            field_bytes += 2
                            if field_bytes > max_field_bytes:
                                raise ValueError(
                                    "CSV field exceeds maximum allowed byte length"
                                )
                            continue
                        in_quotes = False
                        if b in (0x2C, 0x0A, 0x0D):  # ',', '\n', '\r'
                            field_bytes = 0
                            continue
                    if b == 0x22:  # '"'
                        pending_quote = True
                    else:
                        field_bytes += 1
                        if field_bytes > max_field_bytes:
                            raise ValueError(
                                "CSV field exceeds maximum allowed byte length"
                            )
                else:
                    if b == 0x22 and field_bytes == 0:
                        in_quotes = True
                    elif b in (0x2C, 0x0A, 0x0D):
                        field_bytes = 0
                    else:
                        field_bytes += 1
                        if field_bytes > max_field_bytes:
                            raise ValueError(
                                "CSV field exceeds maximum allowed byte length"
                            )
