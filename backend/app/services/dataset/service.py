import hashlib
import tempfile
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq
from fastapi import HTTPException, UploadFile

from app.core.config import settings

ALLOWED_FORMATS = {"csv", "parquet"}


def get_file_format(filename: str) -> str:
    extension = Path(filename).suffix.lower().lstrip(".")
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
    max_size = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
    total_size = 0
    sha256 = hashlib.sha256()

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
                sha256.update(chunk)
                temp.write(chunk)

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
                parquet_file = pq.ParquetFile(temp_path)
                row_count = parquet_file.metadata.num_rows
                column_count = len(parquet_file.schema_arrow.names)
            except HTTPException:
                raise
            except Exception as exc:
                raise HTTPException(
                    status_code=422,
                    detail=f"Invalid Parquet file: {str(exc)}",
                )
        else:
            try:
                sample = pd.read_csv(temp_path, nrows=5)
                if len(sample.columns) == 0:
                    raise ValueError("No columns found")
                column_count = len(sample.columns)
                row_count = 0
                for chunk in pd.read_csv(temp_path, chunksize=10000):
                    row_count += len(chunk)
            except Exception as exc:
                raise HTTPException(
                    status_code=422,
                    detail=f"Invalid CSV file: {str(exc)}",
                )

        if column_count == 0:
            raise HTTPException(
                status_code=422,
                detail="Dataset contains no columns",
            )

        return {
            "temp_path": temp_path,
            "file_format": file_format,
            "file_size_bytes": total_size,
            "sha256_hash": sha256.hexdigest(),
            "row_count": row_count,
            "column_count": column_count,
        }
    except Exception:
        temp_path.unlink(missing_ok=True)
        raise
