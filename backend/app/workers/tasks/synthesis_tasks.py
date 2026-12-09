import time
import uuid
from datetime import datetime, timezone

from celery.exceptions import SoftTimeLimitExceeded

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.metrics import (
    ACTIVE_JOBS,
    JOB_DURATION_SECONDS,
    JOB_FAILURES_TOTAL,
    JOBS_TOTAL,
)
from app.models import BackgroundJob, DatasetVersion
from app.schemas.synthesis import SynthesisRequestPayload
from app.services.synthesis_service import run_synthesis_for_version
from app.workers.celery_app import celery_app
from app.workers.tasks._helpers import (
    claim_queued_job,
    compute_retry_countdown,
    is_transient_retryable_error,
    mark_job_failed,
    prepare_job_for_retry,
    update_job_progress,
)


@celery_app.task(
    bind=True,
    name="app.workers.tasks.synthesis_tasks.test_task",
)
def test_task(self, value: int):
    return {
        "message": "SYNTHFORGE background worker is working",
        "input": value,
        "result": value * 2,
    }


@celery_app.task(
    bind=True,
    name="app.workers.tasks.synthesis_tasks.run_synthesis_job",
    max_retries=settings.CELERY_MAX_RETRIES,
)
def run_synthesis_job(self, job_id: str) -> dict:
    parsed_id = uuid.UUID(job_id)
    with SessionLocal() as db:
        existing = db.get(BackgroundJob, parsed_id)
        if existing is None:
            return {"job_id": job_id, "status": "not_found"}
        if existing.status == "completed":
            return existing.result_summary or {
                "job_id": job_id,
                "status": "completed",
            }
        if existing.synthesis_run_id is not None:
            return {
                "job_id": job_id,
                "status": existing.status,
                "skipped": "duplicate_synthesis_run",
            }

        retries = int(getattr(self.request, "retries", 0) or 0)
        redelivered = bool(
            retries > 0
            or (getattr(self.request, "delivery_info", None) or {}).get("redelivered")
        )
        job = claim_queued_job(
            db,
            parsed_id,
            allow_redelivered_recovery=redelivered,
            retry_count=retries,
        )
        if job is None:
            return {"job_id": job_id, "status": "skipped_duplicate"}

        algorithm = str((job.configuration or {}).get("algorithm") or "unknown")
        ACTIVE_JOBS.labels(job_type="synthesis").inc()
        start = time.perf_counter()
        try:
            if job.progress < 10:
                update_job_progress(db, parsed_id, 10, "loading_dataset")
            version = db.get(DatasetVersion, job.dataset_version_id)
            if version is None or version.dataset_id != job.dataset_id:
                raise ValueError("Dataset version not found for background job")

            if job.progress < 25:
                update_job_progress(db, parsed_id, 25, "training")
            payload = SynthesisRequestPayload(**(job.configuration or {}))
            syn_run = run_synthesis_for_version(
                dataset_id=job.dataset_id,
                version_number=version.version_number,
                payload=payload,
                db=db,
            )

            if job.progress < 90:
                update_job_progress(db, parsed_id, 90, "logging_metrics")
            job.synthesis_run_id = syn_run.id
            job.status = "completed"
            job.progress = 100
            job.current_stage = "completed"
            job.completed_at = datetime.now(timezone.utc)
            job.result_summary = {
                "synthesis_run_id": str(syn_run.id),
                "generated_rows": syn_run.generated_rows,
                "algorithm": syn_run.algorithm,
                "artifact_format": syn_run.artifact_format,
            }
            db.commit()
            elapsed = time.perf_counter() - start
            JOBS_TOTAL.labels(
                job_type="synthesis", algorithm=algorithm, status="completed"
            ).inc()
            JOB_DURATION_SECONDS.labels(
                job_type="synthesis", algorithm=algorithm, status="completed"
            ).observe(elapsed)
            return job.result_summary
        except SoftTimeLimitExceeded as exc:
            elapsed = time.perf_counter() - start
            JOBS_TOTAL.labels(
                job_type="synthesis", algorithm=algorithm, status="failed"
            ).inc()
            JOB_DURATION_SECONDS.labels(
                job_type="synthesis", algorithm=algorithm, status="failed"
            ).observe(elapsed)
            JOB_FAILURES_TOTAL.labels(
                job_type="synthesis", algorithm=algorithm
            ).inc()
            mark_job_failed(
                db, parsed_id, RuntimeError("Task exceeded soft time limit")
            )
            raise
        except Exception as exc:
            current_job = db.get(BackgroundJob, parsed_id)
            has_released_run = (
                current_job is not None and current_job.synthesis_run_id is not None
            )
            if (
                not has_released_run
                and is_transient_retryable_error(exc)
                and retries < self.max_retries
            ):
                prepare_job_for_retry(db, parsed_id, exc, retries + 1)
                raise self.retry(
                    exc=exc,
                    countdown=compute_retry_countdown(retries),
                )

            elapsed = time.perf_counter() - start
            JOBS_TOTAL.labels(
                job_type="synthesis", algorithm=algorithm, status="failed"
            ).inc()
            JOB_DURATION_SECONDS.labels(
                job_type="synthesis", algorithm=algorithm, status="failed"
            ).observe(elapsed)
            JOB_FAILURES_TOTAL.labels(
                job_type="synthesis", algorithm=algorithm
            ).inc()
            mark_job_failed(db, parsed_id, exc)
            raise
        finally:
            ACTIVE_JOBS.labels(job_type="synthesis").dec()
