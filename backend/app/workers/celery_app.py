import os

from celery import Celery
from celery.signals import worker_ready
from prometheus_client import start_http_server

from app.core.config import settings

celery_app = Celery(
    "synthforge",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
    include=[
        "app.workers.tasks.synthesis_tasks",
        "app.workers.tasks.dp_tasks",
        "app.workers.tasks.evaluation_tasks",
        "app.workers.tasks.maintenance_tasks",
    ],
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="Asia/Kolkata",
    enable_utc=True,
    task_track_started=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    worker_cancel_long_running_tasks_on_connection_loss=True,
    task_soft_time_limit=settings.CELERY_TASK_SOFT_TIME_LIMIT,
    task_time_limit=settings.CELERY_TASK_TIME_LIMIT,
    result_expires=settings.CELERY_RESULT_EXPIRES,
    broker_transport_options={
        "visibility_timeout": settings.CELERY_BROKER_VISIBILITY_TIMEOUT
    },
    task_routes={
        "app.workers.tasks.synthesis_tasks.*": {"queue": "cpu_synthesis"},
        "app.workers.tasks.dp_tasks.*": {"queue": "isolated_training"},
        "app.workers.tasks.evaluation_tasks.*": {"queue": "evaluation"},
        "app.workers.tasks.maintenance_tasks.*": {"queue": "maintenance"},
    },
    beat_schedule={
        "recover-stale-jobs-and-dp-reservations": {
            "task": "app.workers.tasks.maintenance_tasks.recover_stale_state",
            "schedule": float(settings.CELERY_MAINTENANCE_INTERVAL_SECONDS),
            "options": {"queue": "maintenance"},
        }
    },
)


@worker_ready.connect
def _start_worker_metrics_server(**kwargs) -> None:
    port = int(os.getenv("CELERY_METRICS_PORT", "9101"))
    try:
        start_http_server(port)
    except OSError:
        # Port already bound in this process
        pass
