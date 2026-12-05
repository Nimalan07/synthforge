import uuid
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.models import BackgroundJob


def sanitize_error(exc: Exception) -> str:
    """Return a concise, single-line error message without stack traces."""
    if isinstance(exc, HTTPException):
        raw = str(exc.detail)
    else:
        raw = f"{type(exc).__name__}: {exc}"
    cleaned = " ".join(raw.splitlines()).strip()
    return cleaned[:500] if cleaned else "Background job failed"


def claim_queued_job(
    db: Session,
    job_id: uuid.UUID,
    allow_redelivered_recovery: bool = False,
) -> BackgroundJob | None:
    """Atomically claim a queued job (or a worker-lost running job on redelivery)."""
    now = datetime.now(timezone.utc)
    allowed_statuses = ["queued", "running"] if allow_redelivered_recovery else ["queued"]
    stmt = (
        update(BackgroundJob)
        .where(BackgroundJob.id == job_id, BackgroundJob.status.in_(allowed_statuses))
        .values(status="running", started_at=now)
    )
    result = db.execute(stmt)
    db.commit()
    if result.rowcount != 1:
        return None
    return db.get(BackgroundJob, job_id)


def recover_stale_running_jobs(
    db: Session,
    stale_after_seconds: int = 1800,
) -> int:
    """Mark jobs stranded in 'running' past stale_after_seconds as failed."""
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=stale_after_seconds)
    now = datetime.now(timezone.utc)
    stmt = (
        update(BackgroundJob)
        .where(
            BackgroundJob.status == "running",
            BackgroundJob.started_at.is_not(None),
            BackgroundJob.started_at < cutoff,
        )
        .values(
            status="failed",
            error_message="Worker lost or execution timed out before completion",
            completed_at=now,
        )
    )
    result = db.execute(stmt)
    db.commit()
    return int(result.rowcount or 0)


def mark_job_failed(db: Session, job_id: uuid.UUID, exc: Exception) -> None:
    """Persist sanitized failure details on a BackgroundJob."""
    db.rollback()
    job = db.get(BackgroundJob, job_id)
    if job is not None:
        job.status = "failed"
        job.error_message = sanitize_error(exc)
        job.completed_at = datetime.now(timezone.utc)
        db.commit()
