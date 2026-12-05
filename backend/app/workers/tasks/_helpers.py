import uuid
from datetime import datetime, timezone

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


def claim_queued_job(db: Session, job_id: uuid.UUID) -> BackgroundJob | None:
    """Atomically transition a job from 'queued' to 'running' to prevent duplicates."""
    now = datetime.now(timezone.utc)
    stmt = (
        update(BackgroundJob)
        .where(BackgroundJob.id == job_id, BackgroundJob.status == "queued")
        .values(status="running", started_at=now)
    )
    result = db.execute(stmt)
    db.commit()
    if result.rowcount != 1:
        return None
    return db.get(BackgroundJob, job_id)


def mark_job_failed(db: Session, job_id: uuid.UUID, exc: Exception) -> None:
    """Persist sanitized failure details on a BackgroundJob."""
    db.rollback()
    job = db.get(BackgroundJob, job_id)
    if job is not None:
        job.status = "failed"
        job.error_message = sanitize_error(exc)
        job.completed_at = datetime.now(timezone.utc)
        db.commit()
