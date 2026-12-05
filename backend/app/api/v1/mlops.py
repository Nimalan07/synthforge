from typing import Any
from urllib.request import urlopen

import redis
from fastapi import APIRouter, Depends, Query
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.services.mlflow_tracking.client import get_mlflow_client

router = APIRouter(tags=["MLOps"])


def _check_http(url: str, timeout: float = 0.6) -> bool:
    try:
        with urlopen(url, timeout=timeout) as resp:
            return 200 <= resp.status < 400
    except Exception:
        return False


@router.get("/mlops/status")
def get_mlops_status(db: Session = Depends(get_db)) -> dict[str, Any]:
    db_status = "disconnected"
    try:
        db.execute(text("SELECT 1"))
        db_status = "connected"
    except Exception:
        db_status = "disconnected"

    redis_status = "disconnected"
    try:
        client = redis.Redis.from_url(
            settings.CELERY_BROKER_URL,
            socket_connect_timeout=0.5,
            socket_timeout=0.5,
        )
        if client.ping():
            redis_status = "connected"
        client.close()
    except Exception:
        redis_status = "disconnected"

    celery_workers = 0
    try:
        from app.workers.celery_app import celery_app

        pong = celery_app.control.inspect(timeout=0.3).ping()
        celery_workers = len(pong) if pong else 0
    except Exception:
        celery_workers = 0

    prometheus_reachable = _check_http("http://localhost:9090/-/ready")
    grafana_reachable = _check_http("http://localhost:3001/api/health")
    mlflow_reachable = _check_http("http://localhost:5000/health", timeout=1.5)

    return {
        "api": "healthy",
        "database": db_status,
        "redis": redis_status,
        "celery_workers": celery_workers,
        "prometheus": "reachable" if prometheus_reachable else "unreachable",
        "grafana": "reachable" if grafana_reachable else "unreachable",
        "mlflow": "reachable" if mlflow_reachable else "unreachable",
        "links": {
            "grafana_dashboard": "http://localhost:3001/d/synthforge-platform-monitoring",
            "prometheus": "http://localhost:9090",
            "mlflow": "http://localhost:5000",
        },
    }


@router.get("/mlops/experiments")
def list_mlflow_experiments(
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    try:
        client = get_mlflow_client()
        exp = client.get_experiment_by_name(settings.MLFLOW_EXPERIMENT_NAME)
        if exp is None:
            return {
                "available": True,
                "experiment_name": settings.MLFLOW_EXPERIMENT_NAME,
                "runs": [],
            }

        runs = client.search_runs(
            experiment_ids=[exp.experiment_id],
            order_by=["attributes.start_time DESC"],
            max_results=limit,
        )

        serialized: list[dict[str, Any]] = []
        for run in runs:
            tags = run.data.tags or {}
            params = run.data.params or {}
            metrics = run.data.metrics or {}
            info = run.info

            is_dp = tags.get("is_differentially_private") == "true" or (
                params.get("algorithm") == "dp_vae"
            )
            dp_accountant = None
            if is_dp or "requested_epsilon" in params or "achieved_epsilon" in metrics:
                dp_accountant = {
                    "dp_status": tags.get("dp_status"),
                    "requested_epsilon": params.get("requested_epsilon"),
                    "achieved_epsilon": metrics.get("achieved_epsilon"),
                    "delta": params.get("delta"),
                    "max_grad_norm": params.get("max_grad_norm"),
                    "noise_multiplier": metrics.get("noise_multiplier"),
                    "sample_rate": metrics.get("sample_rate"),
                    "training_steps": metrics.get("training_steps"),
                    "accountant_type": params.get("accountant_type"),
                    "secure_rng": params.get("secure_rng"),
                }

            serialized.append(
                {
                    "run_id": info.run_id,
                    "run_name": info.run_name or tags.get("mlflow.runName") or info.run_id[:8],
                    "algorithm": tags.get("algorithm") or params.get("algorithm") or "unknown",
                    "status": info.status,
                    "is_differentially_private": tags.get("is_differentially_private") == "true",
                    "dp_status": tags.get("dp_status"),
                    "parameters": params,
                    "fidelity_metrics": {
                        "fidelity_score": metrics.get("fidelity_score"),
                        "numerical_similarity": metrics.get("numerical_similarity"),
                        "categorical_similarity": metrics.get("categorical_similarity"),
                        "correlation_similarity": metrics.get("correlation_similarity"),
                        "missingness_similarity": metrics.get("missingness_similarity"),
                    },
                    "utility_metrics": {
                        "utility_score": metrics.get("utility_score"),
                        "tstr_to_trtr_ratio": metrics.get("tstr_to_trtr_ratio"),
                        "tstr_accuracy": metrics.get("tstr_accuracy"),
                        "tstr_f1": metrics.get("tstr_f1"),
                        "tstr_r2": metrics.get("tstr_r2"),
                    },
                    "privacy_metrics": {
                        "mia_roc_auc": metrics.get("mia_roc_auc"),
                        "nn_close_match_rate": metrics.get("nn_close_match_rate"),
                        "nn_exact_match_rate": metrics.get("nn_exact_match_rate"),
                    },
                    "dp_accountant": dp_accountant,
                    "duration_seconds": metrics.get("generation_duration_seconds"),
                    "start_time": info.start_time,
                    "end_time": info.end_time,
                }
            )

        return {
            "available": True,
            "experiment_name": settings.MLFLOW_EXPERIMENT_NAME,
            "runs": serialized,
        }
    except Exception:
        return {
            "available": False,
            "experiment_name": settings.MLFLOW_EXPERIMENT_NAME,
            "runs": [],
        }
