import time

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.redis_client import get_redis_client
from app.services.dp_synthesis_service import recover_stale_dp_reservations
from app.workers.celery_app import celery_app
from app.workers.tasks._helpers import (
    get_active_celery_task_ids,
    recover_stale_running_jobs_detailed,
)


def _record_beat_heartbeat() -> None:
    client = None
    try:
        client = get_redis_client(url=settings.CELERY_BROKER_URL, socket_timeout=0.5)
        client.set("synthforge:beat:last_heartbeat", str(time.time()), ex=86400)
    except Exception:
        pass
    finally:
        if client is not None:
            try:
                client.close()
            except Exception:
                pass


@celery_app.task(
    bind=True,
    name="app.workers.tasks.maintenance_tasks.recover_stale_state",
)
def recover_stale_state(self) -> dict:
    """Periodic maintenance task to reconcile stale BackgroundJobs and DP reservations."""
    _record_beat_heartbeat()
    active_ids = get_active_celery_task_ids(celery_app)
    with SessionLocal() as db:
        job_counts = recover_stale_running_jobs_detailed(
            db,
            stale_after_seconds=settings.CELERY_STALE_JOB_SECONDS,
            active_task_ids=active_ids,
        )
        dp_counts = recover_stale_dp_reservations(
            db,
            stale_after_seconds=settings.CELERY_STALE_DP_RESERVATION_SECONDS,
            active_task_ids=active_ids,
        )
        return {
            "jobs": job_counts,
            "dp_reservations": dp_counts,
        }
