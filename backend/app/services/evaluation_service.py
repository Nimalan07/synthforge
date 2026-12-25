import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from synthforge_engine.evaluation import evaluate_files

from app.models import DatasetVersion, EvaluationRun, SynthesisRun
from app.services.mlflow_tracking import log_evaluation_metrics
from app.storage import ConfiguredStorageProxy, open_storage_path, storage_exists

storage = ConfiguredStorageProxy()


def _serialize_evaluation(run: EvaluationRun) -> dict[str, Any]:
    results = run.results or {}
    return {
        "id": run.id,
        "synthesis_run_id": run.synthesis_run_id,
        "status": run.status,
        "overall_score": run.overall_score,
        "results": run.results,
        "metrics": results.get("metrics"),
        "privacy_notice": results.get(
            "privacy_notice",
            "Statistical fidelity does not establish privacy protection.",
        ),
        "error_message": run.error_message,
        "started_at": run.started_at,
        "completed_at": run.completed_at,
        "created_at": run.created_at,
    }


def run_evaluation_for_synthesis(
    synthesis_run_id: uuid.UUID,
    db: Session,
) -> dict[str, Any]:
    syn_run = db.get(SynthesisRun, synthesis_run_id)
    if syn_run is None:
        raise HTTPException(
            status_code=404,
            detail="Synthesis run not found",
        )
    if syn_run.status != "succeeded" or not syn_run.artifact_key:
        raise HTTPException(
            status_code=422,
            detail="Cannot evaluate a synthesis run that did not succeed",
        )

    version = db.get(DatasetVersion, syn_run.dataset_version_id)
    if version is None:
        raise HTTPException(
            status_code=404,
            detail="Source dataset version not found",
        )

    if (
        not storage_exists(storage, version.storage_key)
        or not storage_exists(storage, syn_run.artifact_key)
    ):
        raise HTTPException(
            status_code=404,
            detail="Dataset artifact file not found on storage",
        )

    eval_run = EvaluationRun(
        synthesis_run_id=syn_run.id,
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
            report = evaluate_files(
                real_path=real_path,
                synthetic_path=syn_path,
                real_format=version.file_format,
                synthetic_format=syn_run.artifact_format,
            )
        eval_run.status = "succeeded"
        eval_run.overall_score = report["overall_score"]
        eval_run.results = report
        eval_run.completed_at = datetime.now(timezone.utc)

        db.commit()
        db.refresh(eval_run)

        mlflow_run_id = (syn_run.run_metadata or {}).get("mlflow_run_id")
        m = report.get("metrics", {})
        log_evaluation_metrics(
            mlflow_run_id,
            {
                "fidelity_score": report.get("overall_score"),
                "numerical_similarity": m.get("numerical_similarity"),
                "categorical_similarity": m.get("categorical_similarity"),
                "correlation_similarity": m.get("correlation_similarity"),
                "missingness_similarity": m.get("missingness_similarity"),
            },
        )
        return _serialize_evaluation(eval_run)
    except Exception as exc:
        db.rollback()
        failed_run = db.get(EvaluationRun, eval_run.id)
        if failed_run is not None:
            failed_run.status = "failed"
            failed_run.error_message = str(exc)
            failed_run.completed_at = datetime.now(timezone.utc)
            db.commit()
        raise HTTPException(
            status_code=422,
            detail=f"Evaluation failed: {str(exc)}",
        )


def list_evaluations_for_synthesis(
    synthesis_run_id: uuid.UUID,
    db: Session,
) -> list[dict[str, Any]]:
    syn_run = db.get(SynthesisRun, synthesis_run_id)
    if syn_run is None:
        raise HTTPException(
            status_code=404,
            detail="Synthesis run not found",
        )
    runs = db.scalars(
        select(EvaluationRun)
        .where(EvaluationRun.synthesis_run_id == synthesis_run_id)
        .order_by(EvaluationRun.created_at.desc())
    ).all()
    return [_serialize_evaluation(r) for r in runs]


def get_evaluation_run(
    evaluation_id: uuid.UUID,
    db: Session,
) -> dict[str, Any]:
    eval_run = db.get(EvaluationRun, evaluation_id)
    if eval_run is None:
        raise HTTPException(
            status_code=404,
            detail="Evaluation run not found",
        )
    return _serialize_evaluation(eval_run)
