import time
import uuid
from datetime import datetime, timezone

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
from app.workers.tasks._helpers import claim_queued_job, mark_job_failed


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
    max_retries=2,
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

        redelivered = bool(
            getattr(self.request, "retries", 0) > 0
            or (getattr(self.request, "delivery_info", None) or {}).get("redelivered")
        )
        job = claim_queued_job(db, parsed_id, allow_redelivered_recovery=redelivered)
        if job is None:
            return {"job_id": job_id, "status": "skipped_duplicate"}

        algorithm = str((job.configuration or {}).get("algorithm") or "unknown")
        ACTIVE_JOBS.labels(job_type="synthesis").inc()
        start = time.perf_counter()
        try:
            version = db.get(DatasetVersion, job.dataset_version_id)
            if version is None or version.dataset_id != job.dataset_id:
                raise ValueError("Dataset version not found for background job")

            payload = SynthesisRequestPayload(**(job.configuration or {}))
            syn_run = run_synthesis_for_version(
                dataset_id=job.dataset_id,
                version_number=version.version_number,
                payload=payload,
                db=db,
            )

            job.synthesis_run_id = syn_run.id
            job.status = "completed"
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
        except Exception as exc:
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
