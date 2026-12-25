import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload
from synthforge_engine.profiling import profile_file

from app.models import Dataset, DatasetVersion, ProfilingMetric, ProfilingRun
from app.storage import ConfiguredStorageProxy, open_storage_path, storage_exists

storage = ConfiguredStorageProxy()


def _build_metric_rows(run_id: uuid.UUID, report: dict[str, Any]) -> list[ProfilingMetric]:
    return [
        ProfilingMetric(
            profiling_run_id=run_id,
            metric_name="row_count",
            metric_value=float(report["dimensions"]["row_count"]),
        ),
        ProfilingMetric(
            profiling_run_id=run_id,
            metric_name="column_count",
            metric_value=float(report["dimensions"]["column_count"]),
        ),
        ProfilingMetric(
            profiling_run_id=run_id,
            metric_name="missing_percentage",
            metric_value=float(report["missing"]["missing_percentage"]),
        ),
        ProfilingMetric(
            profiling_run_id=run_id,
            metric_name="duplicate_rows",
            metric_value=float(report["duplicates"]["duplicate_rows"]),
        ),
        ProfilingMetric(
            profiling_run_id=run_id,
            metric_name="completeness_score",
            metric_value=float(report["quality"]["completeness_score"]),
        ),
        ProfilingMetric(
            profiling_run_id=run_id,
            metric_name="pii_column_count",
            metric_value=float(len(report["pii_warnings"])),
        ),
        ProfilingMetric(
            profiling_run_id=run_id,
            metric_name="full_profile",
            metric_value=None,
            metric_details=report,
        ),
    ]


def run_profiling_for_version(
    dataset_id: uuid.UUID,
    version_number: int,
    db: Session,
) -> dict[str, Any]:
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

    started_at = datetime.now(timezone.utc)
    run = ProfilingRun(
        dataset_version_id=version.id,
        status="running",
        started_at=started_at,
    )
    db.add(run)
    db.commit()
    db.refresh(run)

    try:
        with open_storage_path(storage, version.storage_key) as file_path:
            report = profile_file(file_path, file_format=version.file_format)
        metrics = _build_metric_rows(run.id, report)
        db.add_all(metrics)

        run.status = "succeeded"
        run.completed_at = datetime.now(timezone.utc)

        dataset = db.get(Dataset, dataset_id)
        if dataset is not None:
            dataset.profile_summary = {
                "latest_run_id": str(run.id),
                "version_number": version_number,
                "dimensions": report["dimensions"],
                "quality": report["quality"],
                "pii_column_count": len(report["pii_warnings"]),
            }

        db.commit()
        db.refresh(run)
        return _serialize_run(run, db)
    except Exception as exc:
        db.rollback()
        failed_run = db.get(ProfilingRun, run.id)
        if failed_run is not None:
            failed_run.status = "failed"
            failed_run.error_message = str(exc)
            failed_run.completed_at = datetime.now(timezone.utc)
            db.commit()
        raise HTTPException(
            status_code=422,
            detail=f"Profiling failed: {str(exc)}",
        )


def list_profiling_runs(
    dataset_id: uuid.UUID,
    version_number: int,
    db: Session,
) -> list[ProfilingRun]:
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
        select(ProfilingRun)
        .where(ProfilingRun.dataset_version_id == version.id)
        .order_by(ProfilingRun.created_at.desc())
    ).all()


def get_profiling_run(run_id: uuid.UUID, db: Session) -> dict[str, Any]:
    run = db.scalar(
        select(ProfilingRun)
        .options(selectinload(ProfilingRun.metrics))
        .where(ProfilingRun.id == run_id)
    )
    if run is None:
        raise HTTPException(
            status_code=404,
            detail="Profiling run not found",
        )
    return _serialize_run(run, db)


def _serialize_run(run: ProfilingRun, db: Session) -> dict[str, Any]:
    metrics = db.scalars(
        select(ProfilingMetric)
        .where(ProfilingMetric.profiling_run_id == run.id)
        .order_by(ProfilingMetric.created_at.asc())
    ).all()

    report = None
    for m in metrics:
        if m.metric_name == "full_profile":
            report = m.metric_details
            break

    return {
        "id": run.id,
        "dataset_version_id": run.dataset_version_id,
        "status": run.status,
        "error_message": run.error_message,
        "started_at": run.started_at,
        "completed_at": run.completed_at,
        "created_at": run.created_at,
        "report": report,
        "metrics": metrics,
    }
