import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from synthforge_engine.preprocessing import run_preprocessing_file

from app.core.config import settings
from app.core.demo import ensure_feature_enabled_in_demo
from app.models import DatasetVersion, PreprocessingRun
from app.schemas.preprocessing import PreprocessingRequest
from app.storage import (
    ConfiguredStorageProxy,
    open_storage_path,
    safe_delete_storage,
    storage_exists,
)

storage = ConfiguredStorageProxy()


def run_preprocessing_for_version(
    dataset_id: uuid.UUID,
    version_number: int,
    payload: PreprocessingRequest,
    db: Session,
) -> PreprocessingRun:
    version = db.scalar(
        select(DatasetVersion).where(
            DatasetVersion.dataset_id == dataset_id,
            DatasetVersion.version_number == version_number,
        )
    )
    if version is None:
        raise HTTPException(
            status_code=404,
            detail="Dataset version not found",
        )

    if not storage_exists(storage, version.storage_key):
        raise HTTPException(
            status_code=404,
            detail="Stored dataset file not found",
        )

    config_dict: dict[str, Any] = payload.model_dump()
    out_fmt = payload.output_format
    if settings.DEMO_MODE and out_fmt == "parquet":
        ensure_feature_enabled_in_demo("Parquet preprocessing output")
    storage_key = f"preprocessed/{uuid.uuid4()}.{out_fmt}"

    run = PreprocessingRun(
        dataset_version_id=version.id,
        status="running",
        config=config_dict,
        started_at=datetime.now(timezone.utc),
    )
    db.add(run)
    db.commit()
    db.refresh(run)

    temp = tempfile.NamedTemporaryFile(suffix=f".{out_fmt}", delete=False)
    temp_path = Path(temp.name)
    temp.close()
    artifact_saved = False

    try:
        with open_storage_path(storage, version.storage_key) as input_path:
            report = run_preprocessing_file(
                input_path=input_path,
                output_path=temp_path,
                config=config_dict,
                input_format=version.file_format,
            )
        storage.save(temp_path, storage_key)
        artifact_saved = True

        run.status = "succeeded"
        run.report = report
        run.output_storage_key = storage_key
        run.output_format = report["output_format"]
        run.output_file_size_bytes = report["output_file_size_bytes"]
        run.row_count = report["row_count_after"]
        run.column_count = report["column_count_after"]
        run.completed_at = datetime.now(timezone.utc)

        db.commit()
        db.refresh(run)
        return run
    except Exception as exc:
        db.rollback()
        if artifact_saved:
            safe_delete_storage(storage, storage_key, context="run_preprocessing_for_version")
        failed_run = db.get(PreprocessingRun, run.id)
        if failed_run is not None:
            failed_run.status = "failed"
            failed_run.error_message = str(exc)
            failed_run.completed_at = datetime.now(timezone.utc)
            db.commit()
        raise HTTPException(
            status_code=422,
            detail=f"Preprocessing failed: {str(exc)}",
        )
    finally:
        temp_path.unlink(missing_ok=True)


def list_preprocessing_runs(
    dataset_id: uuid.UUID,
    version_number: int,
    db: Session,
) -> list[PreprocessingRun]:
    version = db.scalar(
        select(DatasetVersion).where(
            DatasetVersion.dataset_id == dataset_id,
            DatasetVersion.version_number == version_number,
        )
    )
    if version is None:
        raise HTTPException(
            status_code=404,
            detail="Dataset version not found",
        )

    return db.scalars(
        select(PreprocessingRun)
        .where(PreprocessingRun.dataset_version_id == version.id)
        .order_by(PreprocessingRun.created_at.desc())
    ).all()


def get_preprocessing_run(run_id: uuid.UUID, db: Session) -> PreprocessingRun:
    run = db.get(PreprocessingRun, run_id)
    if run is None:
        raise HTTPException(
            status_code=404,
            detail="Preprocessing run not found",
        )
    return run


def get_processed_artifact_path(
    run_id: uuid.UUID,
    db: Session,
) -> tuple[Path, str]:
    run = get_preprocessing_run(run_id, db)
    if run.status != "succeeded" or not run.output_storage_key:
        raise HTTPException(
            status_code=404,
            detail="Processed dataset artifact not available",
        )
    if not storage_exists(storage, run.output_storage_key):
        raise HTTPException(
            status_code=404,
            detail="Stored processed file not found",
        )
    path = storage.get_path(run.output_storage_key)
    filename = f"preprocessed_{run.id}.{run.output_format or 'parquet'}"
    return path, filename
