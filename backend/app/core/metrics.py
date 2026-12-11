import time
from typing import Callable

import redis
from fastapi import Request, Response
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)
from sqlalchemy import func, select
from starlette.middleware.base import BaseHTTPMiddleware

from app.core.config import settings
from app.core.database import SessionLocal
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

REDIS_UP = Gauge(
    "synthforge_redis_up",
    "Whether the Redis broker is reachable (1 = up, 0 = down)",
)

CELERY_WORKERS_UP = Gauge(
    "synthforge_celery_workers_up",
    "Number of responsive Celery workers",
)


def _resolve_route_template(request: Request) -> str:
    route = request.scope.get("route")
    if route is not None and hasattr(route, "path"):
        return str(route.path)
    return "unmatched"


class PrometheusHTTPMiddleware(BaseHTTPMiddleware):
    """Record bounded-cardinality HTTP request counts and latencies."""

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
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


def refresh_platform_gauges() -> None:
    """Refresh active job counts, Redis health, and Celery worker availability."""
    for jt in ("synthesis", "evaluation"):
        ACTIVE_JOBS.labels(job_type=jt).set(0)

    try:
        with SessionLocal() as db:
            rows = db.execute(
                select(BackgroundJob.job_type, func.count(BackgroundJob.id))
                .where(BackgroundJob.status == "running")
                .group_by(BackgroundJob.job_type)
            ).all()
            for job_type, count in rows:
                ACTIVE_JOBS.labels(job_type=job_type).set(float(count))
    except Exception:
        pass

    try:
        client = get_redis_client(url=settings.CELERY_BROKER_URL, socket_timeout=0.5)
        try:
            REDIS_UP.set(1.0 if client.ping() else 0.0)
        finally:
            client.close()
    except Exception:
        REDIS_UP.set(0.0)

    try:
        from app.workers.celery_app import celery_app

        pong = celery_app.control.inspect(timeout=0.3).ping()
        CELERY_WORKERS_UP.set(float(len(pong)) if pong else 0.0)
    except Exception:
        CELERY_WORKERS_UP.set(0.0)


def metrics_response() -> Response:
    refresh_platform_gauges()
    return Response(
        content=generate_latest(),
        media_type=CONTENT_TYPE_LATEST,
    )
