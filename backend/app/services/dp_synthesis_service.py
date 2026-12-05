import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from synthforge_engine.differential_privacy import DPConfig, run_dp_synthesis_file

from app.models import DPSynthesisRun, DatasetVersion
from app.schemas.dp_synthesis import DPSynthesisRequestPayload
from app.services.mlflow_tracking import (
    DPTrackingPayload,
    log_dp_synthesis_run,
)
from app.storage.local import LocalStorage

storage = LocalStorage()


def run_dp_synthesis_for_version(
    dataset_id: uuid.UUID,
    version_number: int,
    payload: DPSynthesisRequestPayload,
    db: Session,
) -> DPSynthesisRun:
    version = db.scalar(
        select(DatasetVersion).where(
            DatasetVersion.dataset_id == dataset_id,
            DatasetVersion.version_number == version_number,
        )
    )
    if version is None:
        raise HTTPException(status_code=404, detail="Dataset version not found")

    input_path = storage.get_path(version.storage_key)
    if not input_path.is_file():
        raise HTTPException(
            status_code=404,
            detail="Stored dataset file not found",
        )

    try:
        cfg = DPConfig(
            num_rows=payload.num_rows,
            target_epsilon=payload.target_epsilon,
            delta=payload.delta,
            max_grad_norm=payload.max_grad_norm,
            epochs=payload.epochs,
            batch_size=payload.batch_size,
            learning_rate=payload.learning_rate,
            latent_dim=payload.latent_dim,
            random_seed=payload.random_seed,
            secure_mode=payload.secure_mode,
            numerical_bounds=payload.numerical_bounds,
            categorical_vocabularies=payload.categorical_vocabularies,
            exclude_identifiers=payload.exclude_identifiers,
            output_format=payload.output_format,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    run = DPSynthesisRun(
        dataset_version_id=version.id,
        algorithm="dp_vae",
        status="running",
        dp_status="experimental",
        configuration=payload.model_dump(),
        requested_epsilon=cfg.target_epsilon,
        delta=cfg.delta,
        max_grad_norm=cfg.max_grad_norm,
        requested_rows=payload.num_rows,
        started_at=datetime.now(timezone.utc),
    )
    db.add(run)
    db.commit()
    db.refresh(run)

    artifact_key = f"dp_synthetic/{run.id}/dp_synthetic_data.{cfg.output_format}"
    temp = tempfile.NamedTemporaryFile(suffix=f".{cfg.output_format}", delete=False)
    temp_path = Path(temp.name)
    temp.close()

    try:
        meta = run_dp_synthesis_file(
            input_path=input_path,
            output_path=temp_path,
            config=cfg,
            input_format=version.file_format,
        )
        storage.save(temp_path, artifact_key)

        acct = meta["accountant"]
        completed_at = datetime.now(timezone.utc)
        duration = (completed_at - run.started_at).total_seconds() if run.started_at else 0.0
        mlflow_run_id = log_dp_synthesis_run(
            DPTrackingPayload(
                dp_run_id=str(run.id),
                dataset_id=str(dataset_id),
                dataset_version=version_number,
                requested_rows=payload.num_rows,
                generated_rows=meta["rows_generated"],
                duration_seconds=duration,
                status="succeeded",
                dp_status=meta["dp_status"],
                requested_epsilon=cfg.target_epsilon,
                achieved_epsilon=acct["epsilon"],
                delta=cfg.delta,
                noise_multiplier=acct["noise_multiplier"],
                max_grad_norm=cfg.max_grad_norm,
                sample_rate=acct["sample_rate"],
                training_steps=acct["training_steps"],
                accountant_type=acct["accountant_type"],
                secure_rng=acct["secure_rng"],
            )
        )
        if mlflow_run_id:
            acct["mlflow_run_id"] = mlflow_run_id

        run.status = "succeeded"
        run.dp_status = meta["dp_status"]
        run.achieved_epsilon = acct["epsilon"]
        run.noise_multiplier = acct["noise_multiplier"]
        run.training_steps = acct["training_steps"]
        run.generated_rows = meta["rows_generated"]
        run.artifact_key = artifact_key
        run.artifact_format = meta["artifact_format"]
        run.accountant_metadata = acct
        run.assumptions = meta["assumptions"]
        run.completed_at = completed_at

        db.commit()
        db.refresh(run)
        return run
    except Exception as exc:
        db.rollback()
        storage.delete(artifact_key)
        failed = db.get(DPSynthesisRun, run.id)
        if failed is not None:
            completed_at = datetime.now(timezone.utc)
            duration = (
                (completed_at - failed.started_at).total_seconds()
                if failed.started_at
                else 0.0
            )
            log_dp_synthesis_run(
                DPTrackingPayload(
                    dp_run_id=str(failed.id),
                    dataset_id=str(dataset_id),
                    dataset_version=version_number,
                    requested_rows=payload.num_rows,
                    generated_rows=None,
                    duration_seconds=duration,
                    status="failed",
                    dp_status="failed",
                    requested_epsilon=cfg.target_epsilon,
                    achieved_epsilon=None,
                    delta=cfg.delta,
                    noise_multiplier=None,
                    max_grad_norm=cfg.max_grad_norm,
                    sample_rate=None,
                    training_steps=None,
                    accountant_type=None,
                    secure_rng=cfg.secure_mode,
                    error_message=str(exc),
                )
            )
            failed.status = "failed"
            failed.error_message = str(exc)
            failed.completed_at = completed_at
            db.commit()
        raise HTTPException(
            status_code=422,
            detail=f"DP synthesis failed: {str(exc)}",
        )
    finally:
        temp_path.unlink(missing_ok=True)


def get_dp_run(run_id: uuid.UUID, db: Session) -> DPSynthesisRun:
    run = db.get(DPSynthesisRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="DP synthesis run not found")
    return run


def get_dp_artifact_path(run_id: uuid.UUID, db: Session) -> tuple[Path, str]:
    run = get_dp_run(run_id, db)
    if run.status != "succeeded" or not run.artifact_key:
        raise HTTPException(
            status_code=404,
            detail="DP synthetic artifact not available",
        )
    path = storage.get_path(run.artifact_key)
    if not path.is_file():
        raise HTTPException(
            status_code=404,
            detail="Stored DP synthetic file not found",
        )
    filename = f"dp_synthetic_{run.id}.{run.artifact_format or 'parquet'}"
    return path, filename
