import codecs
import hashlib
import logging
import ntpath
import re
import tempfile
from pathlib import Path

import pandas as pd
from fastapi import HTTPException, UploadFile
from synthforge_engine.ingestion.limits import validate_csv_field_sizes

from app.core.config import settings

logger = logging.getLogger(__name__)

ALLOWED_FORMATS = {"csv", "parquet"}
_UNSAFE_FILENAME_CHARS_RE = re.compile(r'[\x00-\x1f\x7f"<>|:*?;/\\]+')
_WHITESPACE_RE = re.compile(r"\s+")


def sanitize_filename(
    filename: str | None,
    expected_format: str | None = None,
    max_length: int = 255,
) -> str:
    """Sanitize a user-supplied filename for safe metadata storage and Content-Disposition."""
    raw = (filename or "").strip()
    # Handle both POSIX and Windows separators regardless of host OS.
    basename = ntpath.basename(raw.replace("/", "\\"))
    cleaned = _UNSAFE_FILENAME_CHARS_RE.sub("", basename)
    cleaned = _WHITESPACE_RE.sub(" ", cleaned).strip()

    if expected_format:
        fmt = expected_format.lower().lstrip(".")
        ext = f".{fmt}"
    else:
        ext = Path(cleaned).suffix.lower()

    if ext and cleaned.lower().endswith(ext):
        stem = cleaned[: len(cleaned) - len(ext)]
    else:
        stem = Path(cleaned).stem

    stem = stem.strip().strip(".")
    if not stem or stem in {".", ".."}:
        stem = "dataset"

    max_stem_len = max(1, max_length - len(ext))
    stem = stem[:max_stem_len].rstrip(". ")
    if not stem:
        stem = "dataset"[:max_stem_len]

    return f"{stem}{ext}"


def get_file_format(filename: str) -> str:
    basename = ntpath.basename((filename or "").strip().replace("/", "\\"))
    if not basename or basename in {".", ".."}:
        raise HTTPException(
            status_code=400,
            detail="Filename is required",
        )
    extension = Path(basename).suffix.lower().lstrip(".")
    if extension not in ALLOWED_FORMATS:
        raise HTTPException(
            status_code=415,
            detail="Only CSV and Parquet files are supported",
        )
    return extension


async def inspect_upload(upload: UploadFile) -> dict:
    if not upload.filename:
        raise HTTPException(
            status_code=400,
            detail="Filename is required",
        )

    file_format = get_file_format(upload.filename)
    if settings.DEMO_MODE and file_format == "parquet":
        raise HTTPException(
            status_code=501,
            detail={
                "code": "demo_mode_unsupported",
                "feature": "Parquet dataset upload",
                "message": "Parquet dataset upload is disabled in serverless demo mode; please upload CSV.",
            },
        )
    max_upload_mb = (
        min(settings.MAX_UPLOAD_SIZE_MB, settings.DEMO_MAX_UPLOAD_SIZE_MB)
        if settings.DEMO_MODE
        else settings.MAX_UPLOAD_SIZE_MB
    )
    max_size = max_upload_mb * 1024 * 1024
    max_rows = (
        min(settings.MAX_DATASET_ROWS, settings.DEMO_MAX_DATASET_ROWS)
        if settings.DEMO_MODE
        else settings.MAX_DATASET_ROWS
    )
    max_columns = (
        min(settings.MAX_DATASET_COLUMNS, settings.DEMO_MAX_DATASET_COLUMNS)
        if settings.DEMO_MODE
        else settings.MAX_DATASET_COLUMNS
    )
    max_cells = settings.MAX_DATASET_CELLS
    max_csv_field_bytes = settings.MAX_CSV_FIELD_SIZE_BYTES
    max_parquet_uncompressed = settings.MAX_PARQUET_UNCOMPRESSED_MB * 1024 * 1024
    total_size = 0
    sha256 = hashlib.sha256()
    utf8_decoder = codecs.getincrementaldecoder("utf-8-sig")() if file_format == "csv" else None

    temp = tempfile.NamedTemporaryFile(
        suffix=f".{file_format}",
        delete=False,
    )
    temp_path = Path(temp.name)

    try:
        with temp:
            while True:
                chunk = await upload.read(1024 * 1024)
                if not chunk:
                    break
                total_size += len(chunk)
                if total_size > max_size:
                    raise HTTPException(
                        status_code=413,
                        detail="File exceeds maximum upload size",
                    )
                if file_format == "csv":
                    if b"\x00" in chunk:
                        raise HTTPException(
                            status_code=422,
                            detail="Invalid CSV file: binary or NUL-byte content is not supported",
                        )
                    try:
                        utf8_decoder.decode(chunk, final=False)  # type: ignore[union-attr]
                    except UnicodeDecodeError:
                        raise HTTPException(
                            status_code=422,
                            detail="Invalid CSV file: unsupported text encoding; UTF-8 is required",
                        )
                sha256.update(chunk)
                temp.write(chunk)

        if utf8_decoder is not None:
            try:
                utf8_decoder.decode(b"", final=True)
            except UnicodeDecodeError:
                raise HTTPException(
                    status_code=422,
                    detail="Invalid CSV file: unsupported text encoding; UTF-8 is required",
                )

        if total_size == 0:
            raise HTTPException(
                status_code=400,
                detail="Uploaded file is empty",
            )

        if file_format == "parquet":
            if total_size < 8:
                raise HTTPException(
                    status_code=422,
                    detail="Invalid Parquet file",
                )
            try:
                with temp_path.open("rb") as f:
                    magic_start = f.read(4)
                    f.seek(-4, 2)
                    magic_end = f.read(4)
                if magic_start != b"PAR1" or magic_end != b"PAR1":
                    raise HTTPException(
                        status_code=422,
                        detail="Invalid Parquet file",
                    )
                with temp_path.open("rb") as pf_handle:
                    import pyarrow.parquet as pq

                    parquet_file = pq.ParquetFile(pf_handle)
                    metadata = parquet_file.metadata
                    if (
                        metadata is None
                        or metadata.num_rows < 0
                        or metadata.num_columns <= 0
                    ):
                        raise HTTPException(
                            status_code=422,
                            detail="Invalid or corrupted Parquet metadata",
                        )
                    row_count = metadata.num_rows
                    column_count = len(parquet_file.schema_arrow.names)
                    if column_count > max_columns:
                        raise HTTPException(
                            status_code=422,
                            detail=f"Dataset column count exceeds maximum supported limit ({max_columns})",
                        )
                    if row_count > max_rows:
                        raise HTTPException(
                            status_code=413,
                            detail=f"Dataset row count exceeds maximum supported limit ({max_rows})",
                        )
                    if row_count * column_count > max_cells:
                        raise HTTPException(
                            status_code=413,
                            detail=f"Dataset total cell count exceeds maximum supported limit ({max_cells})",
                        )
                    total_uncompressed = 0
                    for idx in range(metadata.num_row_groups):
                        rg_size = metadata.row_group(idx).total_byte_size
                        if rg_size < 0:
                            raise HTTPException(
                                status_code=422,
                                detail="Invalid or corrupted Parquet metadata",
                            )
                        total_uncompressed += rg_size
                        if total_uncompressed > max_parquet_uncompressed:
                            raise HTTPException(
                                status_code=413,
                                detail="Parquet uncompressed size exceeds maximum supported limit",
                            )
            except HTTPException:
                raise
            except Exception as exc:
                logger.warning("Parquet upload validation failed: %s", type(exc).__name__)
                raise HTTPException(
                    status_code=422,
                    detail="Invalid or corrupted Parquet file",
                )
        else:
            try:
                validate_csv_field_sizes(temp_path, max_csv_field_bytes)
                sample = pd.read_csv(
                    temp_path,
                    nrows=5,
                    encoding="utf-8-sig",
                    on_bad_lines="error",
                )
                if len(sample.columns) == 0:
                    raise ValueError("No columns found")
                column_count = len(sample.columns)
                if column_count > max_columns:
                    raise HTTPException(
                        status_code=422,
                        detail=f"Dataset column count exceeds maximum supported limit ({max_columns})",
                    )
                row_count = 0
                with pd.read_csv(
                    temp_path,
                    chunksize=10_000,
                    encoding="utf-8-sig",
                    on_bad_lines="error",
                ) as reader:
                    for chunk in reader:
                        row_count += len(chunk)
                        if row_count > max_rows:
                            raise HTTPException(
                                status_code=413,
                                detail=f"Dataset row count exceeds maximum supported limit ({max_rows})",
                            )
                        if row_count * column_count > max_cells:
                            raise HTTPException(
                                status_code=413,
                                detail=f"Dataset total cell count exceeds maximum supported limit ({max_cells})",
                            )
            except HTTPException:
                raise
            except Exception as exc:
                logger.warning("CSV upload validation failed: %s", type(exc).__name__)
                raise HTTPException(
                    status_code=422,
                    detail="Invalid CSV file format or inconsistent column structure",
                )

        if column_count == 0:
            raise HTTPException(
                status_code=422,
                detail="Dataset contains no columns",
            )

        return {
            "temp_path": temp_path,
            "sanitized_filename": sanitize_filename(
                upload.filename, expected_format=file_format
            ),
            "file_format": file_format,
            "file_size_bytes": total_size,
            "sha256_hash": sha256.hexdigest(),
            "row_count": row_count,
            "column_count": column_count,
        }
    except Exception:
        temp_path.unlink(missing_ok=True)
        raise
