import uuid

from fastapi import APIRouter, Depends, HTTPException, Header
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import READ_ROLES, WRITE_ROLES, get_current_user
from app.core.database import get_db
from app.core.demo import ensure_feature_enabled_in_demo
from app.core.tenant import (
    authorize_dataset_version,
    authorize_dp_run,
    get_user_organization_ids,
)
from app.models import DPSynthesisRun, Dataset, DatasetVersion, Project, User
from app.schemas.dp_synthesis import (
    DPDatasetVersionBudgetRead,
    DPSynthesisRequestPayload,
    DPSynthesisRunRead,
)
from app.services import dp_synthesis_service
from app.services.dp_synthesis_service import (
    get_dataset_version_dp_budget,
    get_dp_run,
    run_dp_synthesis_for_version,
)
from app.storage import build_artifact_download_response

router = APIRouter(tags=["Differential Privacy"])


@router.post(
    "/datasets/{dataset_id}/versions/{version_number}/synthesize-dp",
    response_model=DPSynthesisRunRead,
    status_code=201,
)
def synthesize_dp_dataset_version(
    dataset_id: uuid.UUID,
    version_number: int,
    payload: DPSynthesisRequestPayload,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ensure_feature_enabled_in_demo("DP-VAE synthesis")
    authorize_dataset_version(db, current_user, dataset_id, version_number, WRITE_ROLES)
    return run_dp_synthesis_for_version(
        dataset_id,
        version_number,
        payload,
        db,
        idempotency_key=idempotency_key,
    )


@router.get(
    "/datasets/{dataset_id}/versions/{version_number}/dp-budget",
    response_model=DPDatasetVersionBudgetRead,
)
def get_dp_budget_for_dataset_version(
    dataset_id: uuid.UUID,
    version_number: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ensure_feature_enabled_in_demo("DP-VAE privacy budget")
    authorize_dataset_version(db, current_user, dataset_id, version_number, READ_ROLES)
    return get_dataset_version_dp_budget(dataset_id, version_number, db)


@router.get("/dp-runs", response_model=list[DPSynthesisRunRead])
def list_dp_runs(
    limit: int = 50,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ensure_feature_enabled_in_demo("DP-VAE synthesis")
    org_ids = get_user_organization_ids(db, current_user.id)
    if not org_ids:
        return []
    return db.scalars(
        select(DPSynthesisRun)
        .join(DatasetVersion, DPSynthesisRun.dataset_version_id == DatasetVersion.id)
        .join(Dataset, DatasetVersion.dataset_id == Dataset.id)
        .join(Project, Dataset.project_id == Project.id)
        .where(Project.organization_id.in_(org_ids))
        .order_by(DPSynthesisRun.created_at.desc())
        .limit(limit)
    ).all()


@router.get("/dp-runs/{run_id}", response_model=DPSynthesisRunRead)
def get_dp_run_detail(
    run_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ensure_feature_enabled_in_demo("DP-VAE synthesis")
    authorize_dp_run(db, current_user, run_id, READ_ROLES)
    return get_dp_run(run_id, db)


@router.get("/dp-runs/{run_id}/download")
def download_dp_synthetic_dataset(
    run_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ensure_feature_enabled_in_demo("DP-VAE synthesis")
    authorize_dp_run(db, current_user, run_id, READ_ROLES)
    run = get_dp_run(run_id, db)
    if run.status != "succeeded" or not run.artifact_key:
        raise HTTPException(
            status_code=404,
            detail="DP synthetic artifact not available",
        )
    filename = f"dp_synthetic_{run.id}.{run.artifact_format or 'parquet'}"
    return build_artifact_download_response(
        dp_synthesis_service.storage,
        run.artifact_key,
        filename,
        "Stored DP synthetic file not found",
    )
