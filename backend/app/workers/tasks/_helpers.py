import random
import uuid
from datetime import datetime, timedelta, timezone

from celery.exceptions import SoftTimeLimitExceeded
from fastapi import HTTPException
from sqlalchemy import func, or_, select, text, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import (
    BackgroundJob,
    EvaluationRun,
    PrivacyEvaluationRun,
    SynthesisRun,
    UtilityEvaluationRun,
)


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
    retry_count: int | None = None,
) -> BackgroundJob | None:
    """Atomically claim a queued job (or a worker-lost running job on redelivery)."""
    now = datetime.now(timezone.utc)
    allowed_statuses = ["queued", "running"] if allow_redelivered_recovery else ["queued"]
    values: dict = {
        "status": "running",
        "started_at": now,
        "last_heartbeat_at": now,
        "current_stage": "loading_dataset",
    }
    if retry_count is not None:
        values["retry_count"] = max(0, int(retry_count))
    stmt = (
        update(BackgroundJob)
        .where(BackgroundJob.id == job_id, BackgroundJob.status.in_(allowed_statuses))
        .values(**values)
    )
    result = db.execute(stmt)
    db.commit()
    if result.rowcount != 1:
        return None
    return db.get(BackgroundJob, job_id)


def update_job_progress(
    db: Session,
    job_id: uuid.UUID,
    progress: int,
    stage: str,
) -> BackgroundJob:
    """Persist monotonic job progress (0-100) and execution stage in PostgreSQL."""
    if not isinstance(progress, int) or progress < 0 or progress > 100:
        raise ValueError("progress must be an integer between 0 and 100")
    cleaned_stage = (stage or "").strip()
    if not cleaned_stage:
        raise ValueError("stage must be non-empty")

    stmt = select(BackgroundJob).where(BackgroundJob.id == job_id)
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        stmt = stmt.with_for_update()

    job = db.scalar(stmt)
    if job is None:
        db.rollback()
        raise ValueError(f"BackgroundJob {job_id} not found")

    if progress < job.progress:
        db.rollback()
        raise ValueError(
            f"Progress cannot move backwards ({job.progress} -> {progress})"
        )

    job.progress = progress
    job.current_stage = cleaned_stage[:60]
    job.last_heartbeat_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(job)
    return job


def touch_job_heartbeat(db: Session, job_id: uuid.UUID) -> None:
    """Update last_heartbeat_at for an active running job."""
    db.execute(
        update(BackgroundJob)
        .where(BackgroundJob.id == job_id, BackgroundJob.status == "running")
        .values(last_heartbeat_at=datetime.now(timezone.utc))
    )
    db.commit()


def is_transient_retryable_error(exc: Exception) -> bool:
    """Return True only for transient infrastructure/connection errors, never permanent or timeout errors."""
    if isinstance(
        exc,
        (
            SoftTimeLimitExceeded,
            ValueError,
            TypeError,
            KeyError,
            HTTPException,
            FileNotFoundError,
        ),
    ):
        return False
    return isinstance(exc, (ConnectionError, TimeoutError, OperationalError))


def compute_retry_countdown(retries: int) -> int:
    """Compute bounded exponential backoff with jitter in seconds."""
    base = max(1, int(settings.CELERY_RETRY_BACKOFF_BASE_SECONDS))
    cap = max(base, int(settings.CELERY_RETRY_BACKOFF_MAX_SECONDS))
    exp = min(cap, base * (2 ** max(0, retries)))
    jitter = random.uniform(0.0, 1.0)
    return int(round(min(float(cap), exp + jitter)))


def prepare_job_for_retry(
    db: Session,
    job_id: uuid.UUID,
    exc: Exception,
    next_retry_count: int,
) -> None:
    """Return job to 'queued' state with incremented retry_count before Celery retry."""
    db.rollback()
    job = db.get(BackgroundJob, job_id)
    if job is not None:
        job.status = "queued"
        job.retry_count = max(job.retry_count, int(next_retry_count))
        job.error_message = sanitize_error(exc)
        job.last_heartbeat_at = datetime.now(timezone.utc)
        db.commit()


def get_active_celery_task_ids(celery_app_instance, timeout: float = 0.5) -> set[str] | None:
    """Best-effort inspection of currently active Celery task IDs; returns None if unreachable."""
    try:
        active = celery_app_instance.control.inspect(timeout=timeout).active()
    except Exception:
        return None
    if not active:
        return set()
    ids: set[str] = set()
    for tasks in active.values():
        if not tasks:
            continue
        for task in tasks:
            tid = task.get("id")
            if tid:
                ids.add(str(tid))
    return ids


def recover_stale_running_jobs_detailed(
    db: Session,
    stale_after_seconds: int = 1800,
    active_task_ids: set[str] | None = None,
) -> dict[str, int]:
    """Safely detect and reconcile stale 'running' BackgroundJob rows."""
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        acquired = db.scalar(text("SELECT pg_try_advisory_xact_lock(723401)"))
        if not acquired:
            return {
                "checked": 0,
                "skipped_active": 0,
                "reconciled_completed": 0,
                "marked_failed": 0,
            }

    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(seconds=stale_after_seconds)
    hb_or_started = func.coalesce(
        BackgroundJob.last_heartbeat_at, BackgroundJob.started_at
    )
    stmt = select(BackgroundJob).where(
        or_(
            (
                (BackgroundJob.status == "running")
                & hb_or_started.is_not(None)
                & (hb_or_started < cutoff)
            ),
            (
                (BackgroundJob.status == "queued")
                & (BackgroundJob.current_stage == "dispatch_pending")
                & (BackgroundJob.created_at < cutoff)
            ),
        )
    )
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        stmt = stmt.with_for_update(skip_locked=True)

    stale_jobs = db.scalars(stmt).all()
    counts = {
        "checked": len(stale_jobs),
        "skipped_active": 0,
        "reconciled_completed": 0,
        "marked_failed": 0,
    }

    for job in stale_jobs:
        if (
            active_task_ids is not None
            and job.celery_task_id
            and job.celery_task_id in active_task_ids
        ):
            job.last_heartbeat_at = now
            counts["skipped_active"] += 1
            continue

        # Reconcile with already-finished domain run if present
        domain_run = None
        if job.job_type == "synthesis" and job.synthesis_run_id is not None:
            domain_run = db.get(SynthesisRun, job.synthesis_run_id)
        elif job.job_type == "evaluation":
            if job.evaluation_run_id is not None:
                domain_run = db.get(EvaluationRun, job.evaluation_run_id)
            elif job.utility_evaluation_run_id is not None:
                domain_run = db.get(UtilityEvaluationRun, job.utility_evaluation_run_id)
            elif job.privacy_evaluation_run_id is not None:
                domain_run = db.get(PrivacyEvaluationRun, job.privacy_evaluation_run_id)

        if domain_run is not None and getattr(domain_run, "status", None) == "succeeded":
            job.status = "completed"
            job.progress = 100
            job.current_stage = "completed"
            job.completed_at = getattr(domain_run, "completed_at", None) or now
            counts["reconciled_completed"] += 1
            continue

        job.status = "failed"
        job.completed_at = now
        if domain_run is not None and getattr(domain_run, "status", None) == "failed":
            err = getattr(domain_run, "error_message", None)
            job.error_message = (
                str(err)[:500]
                if err
                else "Worker lost after domain run failure"
            )
        else:
            job.error_message = "Worker lost or execution timed out before completion"
        counts["marked_failed"] += 1

    db.commit()
    return counts


def recover_stale_running_jobs(
    db: Session,
    stale_after_seconds: int = 1800,
    active_task_ids: set[str] | None = None,
) -> int:
    """Backward-compatible wrapper returning count of recovered stale BackgroundJob rows."""
    counts = recover_stale_running_jobs_detailed(
        db,
        stale_after_seconds=stale_after_seconds,
        active_task_ids=active_task_ids,
    )
    return int(counts["reconciled_completed"] + counts["marked_failed"])


def mark_job_failed(db: Session, job_id: uuid.UUID, exc: Exception) -> None:
    """Persist sanitized failure details on a BackgroundJob."""
    db.rollback()
    job = db.get(BackgroundJob, job_id)
    if job is not None:
        job.status = "failed"
        job.error_message = sanitize_error(exc)
        job.completed_at = datetime.now(timezone.utc)
        db.commit()
