import base64
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import shutil
import time
from typing import Callable
from urllib.request import Request, urlopen

import redis
from fastapi import Request as FastAPIRequest, Response
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)
from sqlalchemy import func, select, text
from starlette.middleware.base import BaseHTTPMiddleware

from app.core.config import PROJECT_ROOT, settings
from app.core.database import SessionLocal, engine
from app.core.redis_client import get_redis_client
from app.models import BackgroundJob

HTTP_REQUESTS_TOTAL = Counter(
    "synthforge_http_requests_total",
    "Total HTTP requests handled by SYNTHFORGE API",
    ["method", "path", "status_code"],
)

HTTP_REQUEST_DURATION_SECONDS = Histogram(
    "synthforge_http_request_duration_seconds",
    "HTTP request latency in seconds",
    ["method", "path"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0),
)

JOBS_TOTAL = Counter(
    "synthforge_jobs_total",
    "Total background jobs processed by status",
    ["job_type", "algorithm", "status"],
)

JOB_DURATION_SECONDS = Histogram(
    "synthforge_job_duration_seconds",
    "Background job execution duration in seconds",
    ["job_type", "algorithm", "status"],
    buckets=(0.1, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0, 60.0, 120.0, 300.0, 600.0),
)

JOB_FAILURES_TOTAL = Counter(
    "synthforge_job_failures_total",
    "Total failed background jobs",
    ["job_type", "algorithm"],
)

ACTIVE_JOBS = Gauge(
    "synthforge_active_jobs",
    "Currently running background jobs",
    ["job_type"],
)

QUEUED_JOBS = Gauge(
    "synthforge_queued_jobs",
    "Currently queued background jobs",
    ["job_type"],
)

FAILED_JOBS = Gauge(
    "synthforge_failed_jobs",
    "Total failed background jobs currently recorded",
    ["job_type"],
)

STALE_JOBS = Gauge(
    "synthforge_stale_jobs",
    "Running background jobs exceeding stale heartbeat threshold",
)

API_READY = Gauge(
    "synthforge_api_ready",
    "Whether API readiness dependencies (DB and Redis) are healthy (1 = ready, 0 = unready)",
)

DB_UP = Gauge(
    "synthforge_db_up",
    "Whether PostgreSQL is reachable (1 = up, 0 = down)",
)

DB_POOL_CHECKED_OUT = Gauge(
    "synthforge_db_pool_checked_out",
    "SQLAlchemy connection pool checked-out connections",
)

DB_POOL_OVERFLOW = Gauge(
    "synthforge_db_pool_overflow",
    "SQLAlchemy connection pool overflow connections",
)

REDIS_UP = Gauge(
    "synthforge_redis_up",
    "Whether the Redis broker is reachable (1 = up, 0 = down)",
)

REDIS_MEMORY_BYTES = Gauge(
    "synthforge_redis_memory_bytes",
    "Redis used memory in bytes",
)

REDIS_CONNECTED_CLIENTS = Gauge(
    "synthforge_redis_connected_clients",
    "Redis connected client count",
)

CELERY_WORKERS_UP = Gauge(
    "synthforge_celery_workers_up",
    "Number of responsive Celery workers",
)

CELERY_QUEUE_DEPTH = Gauge(
    "synthforge_celery_queue_depth",
    "Pending tasks in Celery Redis queue",
    ["queue"],
)

CELERY_TASKS_ACTIVE = Gauge(
    "synthforge_celery_tasks_active",
    "Active Celery tasks across workers",
)

CELERY_TASKS_RESERVED = Gauge(
    "synthforge_celery_tasks_reserved",
    "Reserved Celery tasks across workers",
)

BEAT_LAST_HEARTBEAT_TIMESTAMP = Gauge(
    "synthforge_beat_last_heartbeat_timestamp_seconds",
    "Unix timestamp of last Celery Beat / maintenance heartbeat",
)

MLFLOW_UP = Gauge(
    "synthforge_mlflow_up",
    "Whether MLflow tracking server is reachable (1 = up, 0 = down)",
)

STORAGE_FREE_BYTES = Gauge(
    "synthforge_storage_free_bytes",
    "Free disk space in bytes for storage volume",
    ["volume"],
)

STORAGE_USED_BYTES = Gauge(
    "synthforge_storage_used_bytes",
    "Used disk space in bytes for storage volume",
    ["volume"],
)

STORAGE_LOW_DISK_WARNING = Gauge(
    "synthforge_storage_low_disk_warning",
    "Whether volume free space is below threshold (1 = low, 0 = ok)",
    ["volume"],
)

BACKUP_LAST_STATUS = Gauge(
    "synthforge_backup_last_status",
    "Last backup status (1 = completed, 0 = failed/unknown)",
)

BACKUP_LAST_SUCCESS_TIMESTAMP = Gauge(
    "synthforge_backup_last_success_timestamp_seconds",
    "Unix timestamp of last completed backup",
)

BACKUP_DURATION_SECONDS = Gauge(
    "synthforge_backup_duration_seconds",
    "Duration in seconds of last completed backup",
)

_MONITORED_JOB_TYPES = ("synthesis", "dp_synthesis", "evaluation")
_MONITORED_QUEUES = ("cpu_synthesis", "isolated_training", "evaluation", "maintenance")


def _resolve_route_template(request: FastAPIRequest) -> str:
    route = request.scope.get("route")
    if route is not None and hasattr(route, "path"):
        return str(route.path)
    return "unmatched"


class PrometheusHTTPMiddleware(BaseHTTPMiddleware):
    """Record bounded-cardinality HTTP request counts and latencies."""

    async def dispatch(self, request: FastAPIRequest, call_next: Callable) -> Response:
        if request.url.path == "/metrics":
            return await call_next(request)

        start = time.perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            return response
        finally:
            elapsed = time.perf_counter() - start
            path_label = _resolve_route_template(request)
            method = request.method
            HTTP_REQUESTS_TOTAL.labels(
                method=method,
                path=path_label,
                status_code=str(status_code),
            ).inc()
            HTTP_REQUEST_DURATION_SECONDS.labels(
                method=method,
                path=path_label,
            ).observe(elapsed)


def _resolve_dir(raw_path: str) -> Path:
    p = Path(raw_path)
    if not p.is_absolute():
        p = PROJECT_ROOT / p
    return p


def _refresh_storage_and_backup_gauges() -> None:
    volumes = (
        ("app_storage", _resolve_dir(settings.STORAGE_PATH)),
        ("backup_storage", _resolve_dir(settings.BACKUP_ROOT)),
    )
    for label, path in volumes:
        try:
            target = path if path.exists() else path.parent
            if target.exists():
                usage = shutil.disk_usage(target)
                STORAGE_FREE_BYTES.labels(volume=label).set(float(usage.free))
                STORAGE_USED_BYTES.labels(volume=label).set(float(usage.used))
                STORAGE_LOW_DISK_WARNING.labels(volume=label).set(
                    1.0 if usage.free < settings.STORAGE_LOW_DISK_THRESHOLD_BYTES else 0.0
                )
        except Exception:
            pass

    status_file = _resolve_dir(settings.BACKUP_ROOT) / ".status.json"
    if status_file.exists():
        try:
            data = json.loads(status_file.read_text(encoding="utf-8"))
            last_status = data.get("last_status")
            BACKUP_LAST_STATUS.set(1.0 if last_status == "completed" else 0.0)
            if last_status == "completed":
                completed_at = data.get("last_completed_at")
                if completed_at:
                    dt = datetime.fromisoformat(completed_at)
                    BACKUP_LAST_SUCCESS_TIMESTAMP.set(dt.timestamp())
                dur = data.get("duration_seconds")
                if isinstance(dur, (int, float)):
                    BACKUP_DURATION_SECONDS.set(float(dur))
        except Exception:
            BACKUP_LAST_STATUS.set(0.0)


def refresh_platform_gauges() -> None:
    """Refresh database, pool, Redis, Celery, Beat, MLflow, storage, and backup gauges."""
    for jt in _MONITORED_JOB_TYPES:
        ACTIVE_JOBS.labels(job_type=jt).set(0)
        QUEUED_JOBS.labels(job_type=jt).set(0)
        FAILED_JOBS.labels(job_type=jt).set(0)

    db_ok = False
    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
            db_ok = True
            rows = db.execute(
                select(BackgroundJob.job_type, BackgroundJob.status, func.count(BackgroundJob.id))
                .group_by(BackgroundJob.job_type, BackgroundJob.status)
            ).all()
            for job_type, jstatus, count in rows:
                if job_type not in _MONITORED_JOB_TYPES:
                    continue
                if jstatus == "running":
                    ACTIVE_JOBS.labels(job_type=job_type).set(float(count))
                elif jstatus == "queued":
                    QUEUED_JOBS.labels(job_type=job_type).set(float(count))
                elif jstatus == "failed":
                    FAILED_JOBS.labels(job_type=job_type).set(float(count))

            stale_cutoff = datetime.now(timezone.utc) - timedelta(seconds=settings.CELERY_STALE_JOB_SECONDS)
            stale_count = db.scalar(
                select(func.count(BackgroundJob.id)).where(
                    BackgroundJob.status == "running",
                    func.coalesce(BackgroundJob.last_heartbeat_at, BackgroundJob.started_at, BackgroundJob.created_at)
                    < stale_cutoff,
                )
            ) or 0
            STALE_JOBS.set(float(stale_count))
    except Exception:
        db_ok = False

    DB_UP.set(1.0 if db_ok else 0.0)

    try:
        pool = engine.pool
        if hasattr(pool, "checkedout"):
            DB_POOL_CHECKED_OUT.set(float(pool.checkedout()))
        if hasattr(pool, "overflow"):
            DB_POOL_OVERFLOW.set(float(max(0, pool.overflow())))
    except Exception:
        pass

    redis_ok = False
    try:
        client = get_redis_client(url=settings.CELERY_BROKER_URL, socket_timeout=0.5)
        try:
            redis_ok = bool(client.ping())
            if redis_ok:
                mem_info = client.info("memory")
                cli_info = client.info("clients")
                REDIS_MEMORY_BYTES.set(float(mem_info.get("used_memory", 0)))
                REDIS_CONNECTED_CLIENTS.set(float(cli_info.get("connected_clients", 0)))
                for q in _MONITORED_QUEUES:
                    CELERY_QUEUE_DEPTH.labels(queue=q).set(float(client.llen(q)))
                raw_hb = client.get("synthforge:beat:last_heartbeat")
                if raw_hb is not None:
                    BEAT_LAST_HEARTBEAT_TIMESTAMP.set(float(raw_hb))
        finally:
            client.close()
    except Exception:
        redis_ok = False

    REDIS_UP.set(1.0 if redis_ok else 0.0)
    API_READY.set(1.0 if (db_ok and redis_ok) else 0.0)

    try:
        from app.workers.celery_app import celery_app

        insp = celery_app.control.inspect(timeout=0.3)
        pong = insp.ping()
        CELERY_WORKERS_UP.set(float(len(pong)) if pong else 0.0)
        if pong:
            active_map = insp.active() or {}
            reserved_map = insp.reserved() or {}
            CELERY_TASKS_ACTIVE.set(float(sum(len(v or []) for v in active_map.values())))
            CELERY_TASKS_RESERVED.set(float(sum(len(v or []) for v in reserved_map.values())))
        else:
            CELERY_TASKS_ACTIVE.set(0.0)
            CELERY_TASKS_RESERVED.set(0.0)
    except Exception:
        CELERY_WORKERS_UP.set(0.0)
        CELERY_TASKS_ACTIVE.set(0.0)
        CELERY_TASKS_RESERVED.set(0.0)

    mlflow_ok = False
    try:
        health_url = f"{settings.MLFLOW_TRACKING_URI.rstrip('/')}/health"
        headers: dict[str, str] = {}
        if settings.MLFLOW_TRACKING_USERNAME.strip() and settings.MLFLOW_TRACKING_PASSWORD:
            tok = base64.b64encode(
                f"{settings.MLFLOW_TRACKING_USERNAME.strip()}:{settings.MLFLOW_TRACKING_PASSWORD}".encode("utf-8")
            ).decode("ascii")
            headers["Authorization"] = f"Basic {tok}"
        with urlopen(Request(health_url, headers=headers), timeout=0.6) as resp:
            mlflow_ok = 200 <= resp.status < 400
    except Exception:
        mlflow_ok = False
    MLFLOW_UP.set(1.0 if mlflow_ok else 0.0)

    _refresh_storage_and_backup_gauges()


def metrics_response() -> Response:
    refresh_platform_gauges()
    return Response(
        content=generate_latest(),
        media_type=CONTENT_TYPE_LATEST,
    )
