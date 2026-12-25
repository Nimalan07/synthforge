import base64
from typing import Any
from urllib.request import Request, urlopen
from uuid import UUID

import redis
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.auth import ADMIN_ROLES, READ_ROLES, get_current_user
from app.core.config import settings
from app.core.database import get_db
from app.core.demo import ensure_feature_enabled_in_demo
from app.core.redis_client import get_redis_client
from app.core.tenant import get_user_organization_ids, verify_org_membership
from app.models import Dataset, OrganizationMember, Project, User
from app.services.mlflow_tracking.client import get_mlflow_client

router = APIRouter(tags=["MLOps"])


def _check_http(url: str, timeout: float = 0.6) -> bool:
    try:
        with urlopen(url, timeout=timeout) as resp:
            return 200 <= resp.status < 400
    except Exception:
        return False


@router.get("/mlops/status")
def get_mlops_status(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    ensure_feature_enabled_in_demo("MLOps / MLflow status")
    admin_membership = db.scalar(
        select(OrganizationMember).where(
            OrganizationMember.user_id == current_user.id,
            OrganizationMember.role.in_(ADMIN_ROLES),
        )
    )
    if admin_membership is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator role required to view MLOps infrastructure status",
        )
    db_status = "disconnected"
    try:
        db.execute(text("SELECT 1"))
        db_status = "connected"
    except Exception:
        db_status = "disconnected"

    redis_status = "disconnected"
    try:
        client = get_redis_client(url=settings.CELERY_BROKER_URL, socket_timeout=0.5)
        try:
            if client.ping():
                redis_status = "connected"
        finally:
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
    mlflow_health_url = f"{settings.MLFLOW_TRACKING_URI.rstrip('/')}/health"
    if settings.MLFLOW_TRACKING_USERNAME.strip() and settings.MLFLOW_TRACKING_PASSWORD:
        token = base64.b64encode(
            f"{settings.MLFLOW_TRACKING_USERNAME.strip()}:{settings.MLFLOW_TRACKING_PASSWORD}".encode("utf-8")
        ).decode("ascii")
        try:
            req = Request(
                mlflow_health_url,
                headers={"Authorization": f"Basic {token}"},
            )
            with urlopen(req, timeout=1.5) as resp:
                mlflow_reachable = 200 <= resp.status < 400
        except Exception:
            mlflow_reachable = False
    else:
        mlflow_reachable = _check_http(mlflow_health_url, timeout=1.5)

    return {
        "api": "healthy",
        "database": db_status,
        "redis": redis_status,
        "celery_workers": celery_workers,
        "prometheus": "reachable" if prometheus_reachable else "unreachable",
        "grafana": "reachable" if grafana_reachable else "unreachable",
        "mlflow": "reachable" if mlflow_reachable else "unreachable",
        "links": {
            "grafana_dashboard": "/monitoring",
            "prometheus": "/monitoring",
            "mlflow": "/experiments",
        },
    }


def _parse_uuid(value: Any) -> UUID | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return UUID(value.strip())
    except ValueError:
        return None


@router.get("/mlops/experiments")
def list_mlflow_experiments(
    limit: int = Query(default=50, ge=1, le=200),
    organization_id: UUID | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    ensure_feature_enabled_in_demo("MLOps / MLflow experiments")
    if organization_id is not None:
        verify_org_membership(db, current_user, organization_id, READ_ROLES)
        allowed_org_ids = {organization_id}
    else:
        allowed_org_ids = set(get_user_organization_ids(db, current_user.id))

    if not allowed_org_ids:
        return {
            "available": True,
            "experiment_name": settings.MLFLOW_EXPERIMENT_NAME,
            "runs": [],
        }

    try:
        client = get_mlflow_client()
        exp = client.get_experiment_by_name(settings.MLFLOW_EXPERIMENT_NAME)
        if exp is None:
            return {
                "available": True,
                "experiment_name": settings.MLFLOW_EXPERIMENT_NAME,
                "runs": [],
            }

        fetch_limit = min(max(limit * 4, 200), 1000)
        runs = client.search_runs(
            experiment_ids=[exp.experiment_id],
            order_by=["attributes.start_time DESC"],
            max_results=fetch_limit,
        )

        candidate_dataset_ids: set[UUID] = set()
        for run in runs:
            tags = run.data.tags or {}
            params = run.data.params or {}
            ds_uuid = _parse_uuid(tags.get("dataset_id") or params.get("dataset_id"))
            if ds_uuid is not None:
                candidate_dataset_ids.add(ds_uuid)

        dataset_org_map: dict[UUID, UUID] = {}
        if candidate_dataset_ids:
            rows = db.execute(
                select(Dataset.id, Project.organization_id)
                .join(Project, Dataset.project_id == Project.id)
                .where(Dataset.id.in_(candidate_dataset_ids))
            ).all()
            dataset_org_map = {ds_id: org_id for ds_id, org_id in rows}

        serialized: list[dict[str, Any]] = []
        for run in runs:
            tags = run.data.tags or {}
            params = run.data.params or {}
            metrics = run.data.metrics or {}
            info = run.info

            tag_org_id = _parse_uuid(tags.get("organization_id"))
            ds_uuid = _parse_uuid(tags.get("dataset_id") or params.get("dataset_id"))

            # Fail closed: require explicit, verifiable organization ownership.
            if ds_uuid is not None:
                resolved_org_id = dataset_org_map.get(ds_uuid)
                if resolved_org_id is None:
                    continue
                if tag_org_id is not None and tag_org_id != resolved_org_id:
                    continue
            elif tag_org_id is not None:
                resolved_org_id = tag_org_id
            else:
                continue

            if resolved_org_id not in allowed_org_ids:
                continue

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
            if len(serialized) >= limit:
                break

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
