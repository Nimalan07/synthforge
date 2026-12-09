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
from app.models import BackgroundJob, DPSynthesisRun, DatasetVersion
from app.schemas.dp_synthesis import DPSynthesisRequestPayload
from app.services.dp_synthesis_service import (
    DPExecutionAlreadyOwnedError,
    execute_reserved_dp_synthesis_run,
    release_dp_reservation_safely,
)
from app.workers.celery_app import celery_app
from app.workers.tasks._helpers import (
    claim_queued_job,
    compute_retry_countdown,
    is_transient_retryable_error,
    mark_job_failed,
    prepare_job_for_retry,
    sanitize_error,
    update_job_progress,
)


@celery_app.task(
    bind=True,
    name="app.workers.tasks.dp_tasks.run_dp_synthesis_job",
    max_retries=settings.CELERY_MAX_RETRIES,
)
def run_dp_synthesis_job(self, job_id: str) -> dict:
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
        if existing.dp_synthesis_run_id is None:
            raise ValueError("dp_synthesis_run_id is required for DP synthesis job")

        dp_run = db.get(DPSynthesisRun, existing.dp_synthesis_run_id)
        if dp_run is None:
            raise ValueError("Reserved DPSynthesisRun not found for background job")

        # Duplicate/redelivery guard: if DP run already succeeded or released artifact, reconcile without retraining
        if dp_run.status == "succeeded":
            summary = {
                "dp_synthesis_run_id": str(dp_run.id),
                "achieved_epsilon": dp_run.achieved_epsilon,
                "dp_status": dp_run.dp_status,
                "generated_rows": dp_run.generated_rows,
                "artifact_format": dp_run.artifact_format,
            }
            existing.status = "completed"
            existing.progress = 100
            existing.current_stage = "completed"
            existing.completed_at = dp_run.completed_at or datetime.now(timezone.utc)
            existing.result_summary = summary
            db.commit()
            return summary

        if dp_run.artifact_key is not None:
            return {
                "job_id": job_id,
                "status": existing.status,
                "skipped": "dp_artifact_already_released",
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

        ACTIVE_JOBS.labels(job_type="dp_synthesis").inc()
        start = time.perf_counter()
        try:
            if job.progress < 10:
                update_job_progress(db, parsed_id, 10, "loading_dataset")

            version = db.get(DatasetVersion, job.dataset_version_id)
            if version is None or version.dataset_id != job.dataset_id:
                raise ValueError("Dataset version not found for DP background job")

            payload = DPSynthesisRequestPayload(**(job.configuration or {}))

            def _progress_cb(pct: int, stage: str) -> None:
                cur = db.get(BackgroundJob, parsed_id)
                if cur is not None and cur.progress < pct:
                    update_job_progress(db, parsed_id, pct, stage)

            completed_dp = execute_reserved_dp_synthesis_run(
                run_id=dp_run.id,
                dataset_id=job.dataset_id,
                version_number=version.version_number,
                payload=payload,
                db=db,
                release_on_failure=False,
                progress_callback=_progress_cb,
            )

            summary = {
                "dp_synthesis_run_id": str(completed_dp.id),
                "achieved_epsilon": completed_dp.achieved_epsilon,
                "dp_status": completed_dp.dp_status,
                "generated_rows": completed_dp.generated_rows,
                "artifact_format": completed_dp.artifact_format,
            }
            cur = db.get(BackgroundJob, parsed_id)
            assert cur is not None
            cur.status = "completed"
            cur.progress = 100
            cur.current_stage = "completed"
            cur.completed_at = datetime.now(timezone.utc)
            cur.result_summary = summary
            db.commit()

            elapsed = time.perf_counter() - start
            JOBS_TOTAL.labels(
                job_type="dp_synthesis", algorithm="dp_vae", status="completed"
            ).inc()
            JOB_DURATION_SECONDS.labels(
                job_type="dp_synthesis", algorithm="dp_vae", status="completed"
            ).observe(elapsed)
            return summary
        except DPExecutionAlreadyOwnedError:
            return {
                "job_id": job_id,
                "status": "running",
                "skipped": "dp_run_actively_owned_by_another_worker",
            }
        except SoftTimeLimitExceeded:
            elapsed = time.perf_counter() - start
            JOBS_TOTAL.labels(
                job_type="dp_synthesis", algorithm="dp_vae", status="failed"
            ).inc()
            JOB_DURATION_SECONDS.labels(
                job_type="dp_synthesis", algorithm="dp_vae", status="failed"
            ).observe(elapsed)
            JOB_FAILURES_TOTAL.labels(
                job_type="dp_synthesis", algorithm="dp_vae"
            ).inc()
            release_dp_reservation_safely(
                dp_run.id, "Task exceeded soft time limit", db
            )
            mark_job_failed(
                db, parsed_id, RuntimeError("Task exceeded soft time limit")
            )
            raise
        except Exception as exc:
            cur_dp = db.get(DPSynthesisRun, dp_run.id)
            artifact_released = cur_dp is not None and cur_dp.artifact_key is not None
            if (
                not artifact_released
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
                job_type="dp_synthesis", algorithm="dp_vae", status="failed"
            ).inc()
            JOB_DURATION_SECONDS.labels(
                job_type="dp_synthesis", algorithm="dp_vae", status="failed"
            ).observe(elapsed)
            JOB_FAILURES_TOTAL.labels(
                job_type="dp_synthesis", algorithm="dp_vae"
            ).inc()
            release_dp_reservation_safely(dp_run.id, sanitize_error(exc), db)
            mark_job_failed(db, parsed_id, exc)
            raise
        finally:
            ACTIVE_JOBS.labels(job_type="dp_synthesis").dec()
