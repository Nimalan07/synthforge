import base64
from datetime import datetime, timezone
import time
from typing import Any
from urllib.request import Request, urlopen

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import get_current_user
from app.core.config import settings
from app.core.database import get_db
from app.core.redis_client import get_redis_client
from app.models import User

router = APIRouter(tags=["Health"])

EXPECTED_CELERY_QUEUES = (
    "cpu_synthesis",
    "isolated_training",
    "evaluation",
    "maintenance",
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _check_redis_ping(timeout: float = 0.8) -> bool:
    client = None
    try:
        client = get_redis_client(url=settings.REDIS_URL, socket_timeout=timeout)
        return bool(client.ping())
    except Exception:
        return False
    finally:
        if client is not None:
            try:
                client.close()
            except Exception:
                pass


def _check_mlflow_status(timeout: float = 1.0) -> str:
    health_url = f"{settings.MLFLOW_TRACKING_URI.rstrip('/')}/health"
    headers: dict[str, str] = {}
    if settings.MLFLOW_TRACKING_USERNAME.strip() and settings.MLFLOW_TRACKING_PASSWORD:
        tok = base64.b64encode(
            f"{settings.MLFLOW_TRACKING_USERNAME.strip()}:{settings.MLFLOW_TRACKING_PASSWORD}".encode("utf-8")
        ).decode("ascii")
        headers["Authorization"] = f"Basic {tok}"
    try:
        req = Request(health_url, headers=headers)
        with urlopen(req, timeout=timeout) as resp:
            return "healthy" if 200 <= resp.status < 400 else "unreachable"
    except Exception:
        return "unreachable"


@router.get("/health/live")
def liveness_health() -> dict[str, Any]:
    """Process liveness check; independent of external dependencies."""
    return {
        "status": "alive",
        "timestamp": _utc_now_iso(),
    }


@router.get("/health/ready")
def readiness_health(response: Response, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Readiness check verifying database and Redis connectivity without exposing secrets."""
    db_ok = False
    try:
        db.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False

    redis_ok = _check_redis_ping(timeout=0.8)
    mlflow_status = _check_mlflow_status(timeout=0.8)

    ready = db_ok and redis_ok
    if not ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return {
        "status": "ready" if ready else "unready",
        "components": {
            "database": "healthy" if db_ok else "unhealthy",
            "redis": "healthy" if redis_ok else "unhealthy",
            "mlflow": mlflow_status,
        },
        "timestamp": _utc_now_iso(),
    }


@router.get("/health/database")
def database_health(db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        db.execute(text("SELECT 1"))
        return {
            "status": "healthy",
            "database": "connected",
        }
    except Exception:
        raise HTTPException(
            status_code=503,
            detail="Database connection failed",
        )


@router.get("/health/workers")
def workers_health(
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    """Authenticated Celery worker and Beat scheduler health summary."""
    from app.workers.celery_app import celery_app

    workers_up = 0
    active_tasks = 0
    reserved_tasks = 0
    worker_responsive = False
    try:
        inspector = celery_app.control.inspect(timeout=0.5)
        pong = inspector.ping() or {}
        workers_up = len(pong)
        worker_responsive = workers_up > 0
        if worker_responsive:
            active_map = inspector.active() or {}
            reserved_map = inspector.reserved() or {}
            active_tasks = sum(len(v or []) for v in active_map.values())
            reserved_tasks = sum(len(v or []) for v in reserved_map.values())
    except Exception:
        worker_responsive = False

    beat_last_hb: float | None = None
    beat_healthy = False
    client = None
    try:
        client = get_redis_client(url=settings.CELERY_BROKER_URL, socket_timeout=0.5)
        raw_hb = client.get("synthforge:beat:last_heartbeat")
        if raw_hb is not None:
            beat_last_hb = float(raw_hb)
            beat_healthy = (time.time() - beat_last_hb) <= settings.BEAT_MAX_HEARTBEAT_AGE_SECONDS
    except Exception:
        beat_healthy = False
    finally:
        if client is not None:
            try:
                client.close()
            except Exception:
                pass

    return {
        "status": "healthy" if worker_responsive else "degraded",
        "workers_up": workers_up,
        "expected_queues": list(EXPECTED_CELERY_QUEUES),
        "active_tasks": active_tasks,
        "reserved_tasks": reserved_tasks,
        "beat_healthy": beat_healthy,
        "beat_last_heartbeat_age_seconds": (
            round(max(0.0, time.time() - beat_last_hb), 1)
            if beat_last_hb is not None
            else None
        ),
        "timestamp": _utc_now_iso(),
    }
