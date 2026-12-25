import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from synthforge_engine.synthesis import (
    SynthesisRequest,
    build_generator,
    list_generators,
    run_synthesis_file,
)

from app.core.config import settings
from app.core.demo import ensure_feature_enabled_in_demo
from app.models import DatasetVersion, SynthesisRun
from app.schemas.synthesis import SynthesisRequestPayload
from app.services.mlflow_tracking import (
    SynthesisTrackingPayload,
    log_synthesis_run,
)
from app.storage import (
    ConfiguredStorageProxy,
    open_storage_path,
    safe_delete_storage,
    storage_exists,
)

storage = ConfiguredStorageProxy()


def get_available_algorithms() -> list[dict]:
    return list_generators()


def run_synthesis_for_version(
    dataset_id: uuid.UUID,
    version_number: int,
    payload: SynthesisRequestPayload,
    db: Session,
) -> SynthesisRun:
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

    if settings.DEMO_MODE:
        algo_norm = (payload.algorithm or "").strip().lower()
        if algo_norm in {"ctgan", "tvae"}:
            ensure_feature_enabled_in_demo(f"{algo_norm.upper()} synthesis")
        if payload.output_format == "parquet":
            ensure_feature_enabled_in_demo("Parquet synthesis output")
        if payload.num_rows > settings.DEMO_MAX_SYNTHESIS_ROWS:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"Requested num_rows ({payload.num_rows}) exceeds serverless "
                    f"demo limit of {settings.DEMO_MAX_SYNTHESIS_ROWS}."
                ),
            )

    if not storage_exists(storage, version.storage_key):
        raise HTTPException(
            status_code=404,
            detail="Stored dataset file not found",
        )

    try:
        engine_request = SynthesisRequest(
            algorithm=payload.algorithm,
            num_rows=payload.num_rows,
            random_seed=payload.random_seed,
            parameters=payload.parameters,
            output_format=payload.output_format,
        )
        # Validate algorithm and parameters before persisting a run
        build_generator(engine_request)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    run = SynthesisRun(
        dataset_version_id=version.id,
        algorithm=engine_request.algorithm,
        status="running",
        configuration=payload.model_dump(),
        requested_rows=engine_request.num_rows,
        started_at=datetime.now(timezone.utc),
    )
    db.add(run)
    db.commit()
    db.refresh(run)

    artifact_key = (
        f"synthetic/{run.id}/synthetic_data.{engine_request.output_format}"
    )
    temp = tempfile.NamedTemporaryFile(
        suffix=f".{engine_request.output_format}",
        delete=False,
    )
    temp_path = Path(temp.name)
    temp.close()
    artifact_saved = False

    try:
        with open_storage_path(storage, version.storage_key) as input_path:
            metadata = run_synthesis_file(
                input_path=input_path,
                output_path=temp_path,
                request=engine_request,
                input_format=version.file_format,
            )
        storage.save(temp_path, artifact_key)
        artifact_saved = True

        completed_at = datetime.now(timezone.utc)
        duration = (completed_at - run.started_at).total_seconds() if run.started_at else 0.0
        mlflow_run_id = log_synthesis_run(
            SynthesisTrackingPayload(
                synthesis_run_id=str(run.id),
                dataset_id=str(dataset_id),
                dataset_version=version_number,
                algorithm=engine_request.algorithm,
                requested_rows=engine_request.num_rows,
                generated_rows=metadata["rows_generated"],
                duration_seconds=duration,
                status="succeeded",
                configuration=run.configuration,
            )
        )
        if mlflow_run_id:
            metadata["mlflow_run_id"] = mlflow_run_id

        run.status = "succeeded"
        run.generated_rows = metadata["rows_generated"]
        run.artifact_key = artifact_key
        run.artifact_format = metadata["artifact_format"]
        run.privacy_notice = metadata.get("privacy_notice")
        run.run_metadata = metadata
        run.completed_at = completed_at

        db.commit()
        db.refresh(run)
        return run
    except Exception as exc:
        db.rollback()
        if artifact_saved:
            safe_delete_storage(storage, artifact_key, context="run_synthesis_for_version")
        failed_run = db.get(SynthesisRun, run.id)
        if failed_run is not None:
            completed_at = datetime.now(timezone.utc)
            duration = (
                (completed_at - failed_run.started_at).total_seconds()
                if failed_run.started_at
                else 0.0
            )
            log_synthesis_run(
                SynthesisTrackingPayload(
                    synthesis_run_id=str(failed_run.id),
                    dataset_id=str(dataset_id),
                    dataset_version=version_number,
                    algorithm=engine_request.algorithm,
                    requested_rows=engine_request.num_rows,
                    generated_rows=None,
                    duration_seconds=duration,
                    status="failed",
                    configuration=failed_run.configuration,
                    error_message=str(exc),
                )
            )
            failed_run.status = "failed"
            failed_run.error_message = str(exc)
            failed_run.completed_at = completed_at
            db.commit()
        raise HTTPException(
            status_code=422,
            detail=f"Synthesis failed: {str(exc)}",
        )
    finally:
        temp_path.unlink(missing_ok=True)


def list_synthesis_runs(
    dataset_id: uuid.UUID,
    version_number: int,
    db: Session,
) -> list[SynthesisRun]:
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

    if settings.DEMO_MODE:
        algo_norm = (payload.algorithm or "").strip().lower()
        if algo_norm in {"ctgan", "tvae"}:
            ensure_feature_enabled_in_demo(f"{algo_norm.upper()} synthesis")
        if payload.output_format == "parquet":
            ensure_feature_enabled_in_demo("Parquet synthesis output")
        if payload.num_rows > settings.DEMO_MAX_SYNTHESIS_ROWS:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"Requested num_rows ({payload.num_rows}) exceeds serverless "
                    f"demo limit of {settings.DEMO_MAX_SYNTHESIS_ROWS}."
                ),
            )

    return db.scalars(
        select(SynthesisRun)
        .where(SynthesisRun.dataset_version_id == version.id)
        .order_by(SynthesisRun.created_at.desc())
    ).all()


def get_synthesis_run(run_id: uuid.UUID, db: Session) -> SynthesisRun:
    run = db.get(SynthesisRun, run_id)
    if run is None:
        raise HTTPException(
            status_code=404,
            detail="Synthesis run not found",
        )
    return run


def get_synthetic_artifact_path(
    run_id: uuid.UUID,
    db: Session,
) -> tuple[Path, str]:
    run = get_synthesis_run(run_id, db)
    if run.status != "succeeded" or not run.artifact_key:
        raise HTTPException(
            status_code=404,
            detail="Synthetic dataset artifact not available",
        )
    if not storage_exists(storage, run.artifact_key):
        raise HTTPException(
            status_code=404,
            detail="Stored synthetic file not found",
        )
    path = storage.get_path(run.artifact_key)
    filename = f"synthetic_{run.id}.{run.artifact_format or 'parquet'}"
    return path, filename
