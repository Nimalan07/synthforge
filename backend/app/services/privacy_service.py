import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from synthforge_engine.privacy import PrivacyConfig, evaluate_privacy_files

from app.models import DatasetVersion, PrivacyEvaluationRun, SynthesisRun
from app.schemas.privacy import PrivacyEvaluationRequest
from app.services.mlflow_tracking import log_evaluation_metrics
from app.storage import ConfiguredStorageProxy, open_storage_path, storage_exists

storage = ConfiguredStorageProxy()


def _serialize_privacy(run: PrivacyEvaluationRun) -> dict[str, Any]:
    results = run.results or {}
    return {
        "id": run.id,
        "synthesis_run_id": run.synthesis_run_id,
        "status": run.status,
        "configuration": run.configuration,
        "risk_indicators": run.risk_indicators,
        "results": run.results,
        "privacy_notice": results.get(
            "privacy_notice",
            "Observed attack metrics measure empirical risk indicators; "
            "they do not establish differential privacy or guarantee safety.",
        ),
        "error_message": run.error_message,
        "started_at": run.started_at,
        "completed_at": run.completed_at,
        "created_at": run.created_at,
    }


def run_privacy_evaluation(
    synthesis_run_id: uuid.UUID,
    payload: PrivacyEvaluationRequest,
    db: Session,
) -> dict[str, Any]:
    syn_run = db.get(SynthesisRun, synthesis_run_id)
    if syn_run is None:
        raise HTTPException(status_code=404, detail="Synthesis run not found")
    if syn_run.status != "succeeded" or not syn_run.artifact_key:
        raise HTTPException(
            status_code=422,
            detail="Cannot evaluate privacy for a synthesis run that did not succeed",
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

    try:
        cfg = PrivacyConfig(
            sensitive_columns=payload.sensitive_columns,
            quasi_identifier_columns=payload.quasi_identifier_columns,
            holdout_ratio=payload.holdout_ratio,
            calibration_ratio=payload.calibration_ratio,
            nn_distance_threshold=payload.nn_distance_threshold,
            random_seed=payload.random_seed,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    eval_run = PrivacyEvaluationRun(
        synthesis_run_id=syn_run.id,
        status="running",
        configuration=payload.model_dump(),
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
            report = evaluate_privacy_files(
                real_path=real_path,
                synthetic_path=syn_path,
                config=cfg,
                real_format=version.file_format,
                synthetic_format=syn_run.artifact_format,
            )
        eval_run.status = "succeeded"
        eval_run.risk_indicators = report["risk_indicators"]
        eval_run.results = report
        eval_run.completed_at = datetime.now(timezone.utc)

        db.commit()
        db.refresh(eval_run)

        mlflow_run_id = (syn_run.run_metadata or {}).get("mlflow_run_id")
        mia = report.get("membership_inference", {})
        nn = report.get("nearest_neighbor", {})
        log_evaluation_metrics(
            mlflow_run_id,
            {
                "mia_roc_auc": mia.get("roc_auc"),
                "nn_close_match_rate": nn.get("close_match_rate"),
                "nn_exact_match_rate": nn.get("exact_match_rate"),
            },
        )
        return _serialize_privacy(eval_run)
    except Exception as exc:
        db.rollback()
        failed = db.get(PrivacyEvaluationRun, eval_run.id)
        if failed is not None:
            failed.status = "failed"
            failed.error_message = str(exc)
            failed.completed_at = datetime.now(timezone.utc)
            db.commit()
        raise HTTPException(
            status_code=422,
            detail=f"Privacy evaluation failed: {str(exc)}",
        )


def get_privacy_run(privacy_id: uuid.UUID, db: Session) -> dict[str, Any]:
    run = db.get(PrivacyEvaluationRun, privacy_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Privacy evaluation run not found")
    return _serialize_privacy(run)


def list_privacy_runs_for_synthesis(
    synthesis_run_id: uuid.UUID,
    db: Session,
) -> list[dict[str, Any]]:
    syn_run = db.get(SynthesisRun, synthesis_run_id)
    if syn_run is None:
        raise HTTPException(status_code=404, detail="Synthesis run not found")
    runs = db.scalars(
        select(PrivacyEvaluationRun)
        .where(PrivacyEvaluationRun.synthesis_run_id == synthesis_run_id)
        .order_by(PrivacyEvaluationRun.created_at.desc())
    ).all()
    return [_serialize_privacy(r) for r in runs]
