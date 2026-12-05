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
from app.models import BackgroundJob, SynthesisRun
from app.schemas.privacy import PrivacyEvaluationRequest
from app.schemas.utility import UtilityEvaluationRequest
from app.services.evaluation_service import run_evaluation_for_synthesis
from app.services.privacy_service import run_privacy_evaluation
from app.services.utility_service import run_utility_evaluation
from app.workers.celery_app import celery_app
from app.workers.tasks._helpers import claim_queued_job, mark_job_failed


@celery_app.task(
    bind=True,
    name="app.workers.tasks.evaluation_tasks.run_evaluation_job",
    max_retries=2,
)
def run_evaluation_job(self, job_id: str) -> dict:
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
        if (
            existing.evaluation_run_id is not None
            or existing.utility_evaluation_run_id is not None
            or existing.privacy_evaluation_run_id is not None
        ):
            return {
                "job_id": job_id,
                "status": existing.status,
                "skipped": "duplicate_evaluation_run",
            }

        redelivered = bool(
            getattr(self.request, "retries", 0) > 0
            or (getattr(self.request, "delivery_info", None) or {}).get("redelivered")
        )
        job = claim_queued_job(db, parsed_id, allow_redelivered_recovery=redelivered)
        if job is None:
            return {"job_id": job_id, "status": "skipped_duplicate"}

        eval_type = job.evaluation_type or "fidelity"
        algorithm_label = "unknown"
        ACTIVE_JOBS.labels(job_type="evaluation").inc()
        start = time.perf_counter()
        try:
            if job.synthesis_run_id is None:
                raise ValueError("synthesis_run_id is required for evaluation job")

            syn_run = db.get(SynthesisRun, job.synthesis_run_id)
            if syn_run is None:
                raise ValueError("Synthesis run not found")
            if syn_run.dataset_version_id != job.dataset_version_id:
                raise ValueError(
                    "Synthesis run does not match the job's dataset version"
                )
            algorithm_label = syn_run.algorithm or "unknown"

            config = job.configuration or {}

            if eval_type == "fidelity":
                res = run_evaluation_for_synthesis(syn_run.id, db)
                job.evaluation_run_id = res["id"]
                job.result_summary = {
                    "evaluation_type": "fidelity",
                    "evaluation_run_id": str(res["id"]),
                    "overall_score": res.get("overall_score"),
                }
            elif eval_type == "utility":
                payload = UtilityEvaluationRequest(**config)
                res = run_utility_evaluation(syn_run.id, payload, db)
                job.utility_evaluation_run_id = res["id"]
                job.result_summary = {
                    "evaluation_type": "utility",
                    "utility_evaluation_run_id": str(res["id"]),
                    "utility_score": res.get("utility_score"),
                    "tstr_to_trtr_ratio": res.get("tstr_to_trtr_ratio"),
                }
            elif eval_type == "privacy":
                payload = PrivacyEvaluationRequest(**config)
                res = run_privacy_evaluation(syn_run.id, payload, db)
                job.privacy_evaluation_run_id = res["id"]
                job.result_summary = {
                    "evaluation_type": "privacy",
                    "privacy_evaluation_run_id": str(res["id"]),
                    "risk_indicators": res.get("risk_indicators"),
                }
            else:
                raise ValueError(f"Unsupported evaluation_type: {eval_type}")

            job.status = "completed"
            job.completed_at = datetime.now(timezone.utc)
            db.commit()
            elapsed = time.perf_counter() - start
            JOBS_TOTAL.labels(
                job_type="evaluation", algorithm=algorithm_label, status="completed"
            ).inc()
            JOB_DURATION_SECONDS.labels(
                job_type="evaluation", algorithm=algorithm_label, status="completed"
            ).observe(elapsed)
            return job.result_summary
        except Exception as exc:
            elapsed = time.perf_counter() - start
            JOBS_TOTAL.labels(
                job_type="evaluation", algorithm=algorithm_label, status="failed"
            ).inc()
            JOB_DURATION_SECONDS.labels(
                job_type="evaluation", algorithm=algorithm_label, status="failed"
            ).observe(elapsed)
            JOB_FAILURES_TOTAL.labels(
                job_type="evaluation", algorithm=algorithm_label
            ).inc()
            mark_job_failed(db, parsed_id, exc)
            raise
        finally:
            ACTIVE_JOBS.labels(job_type="evaluation").dec()
