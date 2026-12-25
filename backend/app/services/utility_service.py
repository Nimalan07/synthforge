import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from synthforge_engine.utility import (
    RepeatedUtilityConfig,
    UtilityConfig,
    evaluate_utility_files,
    evaluate_utility_repeated_files,
)

from app.core.config import settings
from app.models import DatasetVersion, SynthesisRun, UtilityEvaluationRun
from app.schemas.utility import UtilityEvaluationRequest
from app.services.mlflow_tracking import log_evaluation_metrics
from app.storage import ConfiguredStorageProxy, open_storage_path, storage_exists

storage = ConfiguredStorageProxy()


def _serialize_utility(run: UtilityEvaluationRun) -> dict[str, Any]:
    results = run.results or {}
    return {
        "id": run.id,
        "synthesis_run_id": run.synthesis_run_id,
        "target_column": run.target_column,
        "task_type": run.task_type,
        "model_family": run.model_family,
        "status": run.status,
        "utility_score": run.utility_score,
        "tstr_to_trtr_ratio": run.tstr_to_trtr_ratio,
        "results": run.results,
        "privacy_notice": results.get(
            "privacy_notice",
            "High downstream ML utility (TSTR) does not establish privacy protection.",
        ),
        "error_message": run.error_message,
        "started_at": run.started_at,
        "completed_at": run.completed_at,
        "created_at": run.created_at,
    }


def run_utility_evaluation(
    synthesis_run_id: uuid.UUID,
    payload: UtilityEvaluationRequest,
    db: Session,
) -> dict[str, Any]:
    syn_run = db.get(SynthesisRun, synthesis_run_id)
    if syn_run is None:
        raise HTTPException(status_code=404, detail="Synthesis run not found")
    if syn_run.status != "succeeded" or not syn_run.artifact_key:
        raise HTTPException(
            status_code=422,
            detail="Cannot evaluate utility for a synthesis run that did not succeed",
        )

    version = db.get(DatasetVersion, syn_run.dataset_version_id)
    if version is None:
        raise HTTPException(status_code=404, detail="Source dataset version not found")

    if (
        not storage_exists(storage, version.storage_key)
        or not storage_exists(storage, syn_run.artifact_key)
    ):
        raise HTTPException(
            status_code=404,
            detail="Dataset artifact file not found on storage",
        )

    is_repeated = payload.n_splits > 1 or payload.seeds is not None
    if settings.DEMO_MODE:
        requested_splits = (
            len(payload.seeds) if payload.seeds is not None else payload.n_splits
        )
        if requested_splits > settings.DEMO_MAX_UTILITY_SPLITS:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"Requested evaluation splits ({requested_splits}) exceeds "
                    f"serverless demo limit of {settings.DEMO_MAX_UTILITY_SPLITS}."
                ),
            )
    try:
        if is_repeated:
            cfg = RepeatedUtilityConfig(
                target_column=payload.target_column,
                task_type=payload.task_type,
                test_size=payload.test_size,
                random_seed=payload.random_seed,
                model_family=payload.model_family,
                n_splits=payload.n_splits,
                seeds=payload.seeds,
            )
        else:
            cfg = UtilityConfig(
                target_column=payload.target_column,
                task_type=payload.task_type,
                test_size=payload.test_size,
                random_seed=payload.random_seed,
                model_family=payload.model_family,
            )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    eval_run = UtilityEvaluationRun(
        synthesis_run_id=syn_run.id,
        target_column=cfg.target_column,
        task_type=cfg.task_type,
        model_family=cfg.model_family,
        status="running",
        started_at=datetime.now(timezone.utc),
    )
    db.add(eval_run)
    db.commit()
    db.refresh(eval_run)

    try:
        with (
            open_storage_path(storage, version.storage_key) as real_path,
            open_storage_path(storage, syn_run.artifact_key) as syn_path,
        ):
            if is_repeated:
                assert isinstance(cfg, RepeatedUtilityConfig)
                report = evaluate_utility_repeated_files(
                    real_path=real_path,
                    synthetic_path=syn_path,
                    config=cfg,
                    real_format=version.file_format,
                    synthetic_format=syn_run.artifact_format,
                )
            else:
                assert isinstance(cfg, UtilityConfig)
                report = evaluate_utility_files(
                    real_path=real_path,
                    synthetic_path=syn_path,
                    config=cfg,
                    real_format=version.file_format,
                    synthetic_format=syn_run.artifact_format,
                )
        eval_run.status = "succeeded"
        eval_run.task_type = report["task_type"]
        eval_run.utility_score = report["utility_score"]
        eval_run.tstr_to_trtr_ratio = report["tstr_to_trtr_ratio"]
        eval_run.results = report
        eval_run.completed_at = datetime.now(timezone.utc)

        db.commit()
        db.refresh(eval_run)

        mlflow_run_id = (syn_run.run_metadata or {}).get("mlflow_run_id")
        tstr = report.get("tstr", {})
        mlflow_metrics: dict[str, Any] = {
            "utility_score": report.get("utility_score"),
            "tstr_to_trtr_ratio": report.get("tstr_to_trtr_ratio"),
            "tstr_accuracy": tstr.get("accuracy"),
            "tstr_f1": tstr.get("f1"),
            "tstr_r2": tstr.get("r2"),
        }
        repeated_info = report.get("repeated_evaluation")
        if repeated_info:
            mlflow_metrics["n_splits_succeeded"] = repeated_info.get("n_splits_succeeded")
            score_std = (repeated_info.get("utility_score_stats") or {}).get("std")
            if score_std is not None:
                mlflow_metrics["utility_score_std"] = score_std

        log_evaluation_metrics(mlflow_run_id, mlflow_metrics)
        return _serialize_utility(eval_run)
    except Exception as exc:
        db.rollback()
        failed = db.get(UtilityEvaluationRun, eval_run.id)
        if failed is not None:
            failed.status = "failed"
            failed.error_message = str(exc)
            failed.completed_at = datetime.now(timezone.utc)
            db.commit()
        raise HTTPException(
            status_code=422,
            detail=f"Utility evaluation failed: {str(exc)}",
        )


def get_utility_run(utility_id: uuid.UUID, db: Session) -> dict[str, Any]:
    run = db.get(UtilityEvaluationRun, utility_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Utility evaluation run not found")
    return _serialize_utility(run)


def list_utility_runs_for_synthesis(
    synthesis_run_id: uuid.UUID,
    db: Session,
) -> list[dict[str, Any]]:
    syn_run = db.get(SynthesisRun, synthesis_run_id)
    if syn_run is None:
        raise HTTPException(status_code=404, detail="Synthesis run not found")
    runs = db.scalars(
        select(UtilityEvaluationRun)
        .where(UtilityEvaluationRun.synthesis_run_id == synthesis_run_id)
        .order_by(UtilityEvaluationRun.created_at.desc())
    ).all()
    return [_serialize_utility(r) for r in runs]
