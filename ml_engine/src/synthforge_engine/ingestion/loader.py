from pathlib import Path

import pandas as pd

from synthforge_engine.ingestion.limits import (
    get_dataset_resource_limits,
    validate_csv_field_sizes,
)


def _validate_parquet_limits(
    path: Path,
    max_rows: int,
    max_columns: int,
    max_cells: int,
    max_uncompressed_bytes: int,
) -> None:
    import pyarrow.parquet as pq

    parquet_file = pq.ParquetFile(path)
    metadata = parquet_file.metadata
    if metadata is None or metadata.num_rows < 0 or metadata.num_columns <= 0:
        raise ValueError("Invalid or incomplete Parquet metadata")

    if metadata.num_columns > max_columns:
        raise ValueError(
            f"Dataset column count ({metadata.num_columns}) exceeds maximum ({max_columns})"
        )
    if metadata.num_rows > max_rows:
        raise ValueError(
            f"Dataset row count ({metadata.num_rows}) exceeds maximum ({max_rows})"
        )
    if metadata.num_rows * metadata.num_columns > max_cells:
        raise ValueError(
            f"Dataset total cell count ({metadata.num_rows * metadata.num_columns}) exceeds maximum ({max_cells})"
        )

    total_uncompressed = 0
    for idx in range(metadata.num_row_groups):
        rg_size = metadata.row_group(idx).total_byte_size
        if rg_size < 0:
            raise ValueError("Invalid Parquet row-group byte size metadata")
        total_uncompressed += rg_size
        if total_uncompressed > max_uncompressed_bytes:
            raise ValueError(
                f"Parquet uncompressed size exceeds maximum ({max_uncompressed_bytes} bytes)"
            )


def _load_bounded_csv(
    path: Path,
    max_rows: int,
    max_columns: int,
    max_cells: int,
    max_csv_field_size_bytes: int,
) -> pd.DataFrame:
    validate_csv_field_sizes(path, max_csv_field_size_bytes)

    header = pd.read_csv(path, nrows=0, encoding="utf-8-sig")
    col_count = len(header.columns)
    if col_count == 0:
        raise ValueError("Dataset contains no columns")
    if col_count > max_columns:
        raise ValueError(
            f"Dataset column count ({col_count}) exceeds maximum ({max_columns})"
        )

    chunks: list[pd.DataFrame] = []
    total_rows = 0
    with pd.read_csv(
        path,
        chunksize=50_000,
        encoding="utf-8-sig",
        on_bad_lines="error",
    ) as reader:
        for chunk in reader:
            total_rows += len(chunk)
            if total_rows > max_rows:
                raise ValueError(
                    f"Dataset row count exceeds maximum ({max_rows})"
                )
            if total_rows * col_count > max_cells:
                raise ValueError(
                    f"Dataset total cell count ({total_rows * col_count}) exceeds maximum ({max_cells})"
                )
            chunks.append(chunk)

    if not chunks:
        return header
    if len(chunks) == 1:
        return chunks[0]
    return pd.concat(chunks, ignore_index=True)


def load_dataset(
    file_path: str | Path,
    file_format: str | None = None,
    *,
    max_rows: int | None = None,
    max_columns: int | None = None,
    max_cells: int | None = None,
    max_parquet_uncompressed_bytes: int | None = None,
    max_csv_field_size_bytes: int | None = None,
) -> pd.DataFrame:
    """Load a CSV or Parquet dataset from disk into a DataFrame with resource bounds."""
    path = Path(file_path)
    if not path.is_file():
        raise FileNotFoundError(f"Dataset file not found: {path}")

    limits = get_dataset_resource_limits()
    eff_max_rows = limits.max_rows if max_rows is None else max_rows
    eff_max_columns = limits.max_columns if max_columns is None else max_columns
    eff_max_cells = limits.max_cells if max_cells is None else max_cells
    eff_max_pq_bytes = (
        limits.max_parquet_uncompressed_bytes
        if max_parquet_uncompressed_bytes is None
        else max_parquet_uncompressed_bytes
    )
    eff_max_field_bytes = (
        limits.max_csv_field_size_bytes
        if max_csv_field_size_bytes is None
        else max_csv_field_size_bytes
    )

    fmt = (file_format or path.suffix.lstrip(".")).lower()
    if fmt == "csv":
        df = _load_bounded_csv(
            path,
            max_rows=eff_max_rows,
            max_columns=eff_max_columns,
            max_cells=eff_max_cells,
            max_csv_field_size_bytes=eff_max_field_bytes,
        )
    elif fmt == "parquet":
        _validate_parquet_limits(
            path,
            max_rows=eff_max_rows,
            max_columns=eff_max_columns,
            max_cells=eff_max_cells,
            max_uncompressed_bytes=eff_max_pq_bytes,
        )
        df = pd.read_parquet(path)
        if len(df.columns) > eff_max_columns:
            raise ValueError(
                f"Dataset column count ({len(df.columns)}) exceeds maximum ({eff_max_columns})"
            )
        if len(df) > eff_max_rows:
            raise ValueError(
                f"Dataset row count ({len(df)}) exceeds maximum ({eff_max_rows})"
            )
        if len(df) * len(df.columns) > eff_max_cells:
            raise ValueError(
                f"Dataset total cell count ({len(df) * len(df.columns)}) exceeds maximum ({eff_max_cells})"
            )
    else:
        raise ValueError(f"Unsupported file format: {fmt}")

    if len(df.columns) == 0:
        raise ValueError("Dataset contains no columns")

    return df
