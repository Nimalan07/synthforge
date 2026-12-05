import uuid

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import READ_ROLES, WRITE_ROLES, get_current_user
from app.core.database import get_db
from app.core.tenant import (
    authorize_dataset_version,
    authorize_synthesis_run,
    get_user_organization_ids,
)
from app.models import Dataset, DatasetVersion, Project, SynthesisRun, User
from app.schemas.synthesis import (
    AlgorithmInfo,
    SynthesisRequestPayload,
    SynthesisRunRead,
)
from app.services.synthesis_service import (
    get_available_algorithms,
    get_synthesis_run,
    get_synthetic_artifact_path,
    list_synthesis_runs,
    run_synthesis_for_version,
)

router = APIRouter(tags=["Synthesis"])


@router.get("/synthesis/algorithms", response_model=list[AlgorithmInfo])
def list_synthesis_algorithms():
    return get_available_algorithms()


@router.post(
    "/datasets/{dataset_id}/versions/{version_number}/synthesize",
    response_model=SynthesisRunRead,
    status_code=201,
)
def synthesize_dataset_version(
    dataset_id: uuid.UUID,
    version_number: int,
    payload: SynthesisRequestPayload,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    authorize_dataset_version(db, current_user, dataset_id, version_number, WRITE_ROLES)
    return run_synthesis_for_version(dataset_id, version_number, payload, db)


@router.get(
    "/datasets/{dataset_id}/versions/{version_number}/synthesis-runs",
    response_model=list[SynthesisRunRead],
)
def get_version_synthesis_runs(
    dataset_id: uuid.UUID,
    version_number: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    authorize_dataset_version(db, current_user, dataset_id, version_number, READ_ROLES)
    return list_synthesis_runs(dataset_id, version_number, db)


@router.get("/synthesis-runs", response_model=list[SynthesisRunRead])
def list_all_synthesis_runs(
    limit: int = 50,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    org_ids = get_user_organization_ids(db, current_user.id)
    if not org_ids:
        return []
    return db.scalars(
        select(SynthesisRun)
        .join(DatasetVersion, SynthesisRun.dataset_version_id == DatasetVersion.id)
        .join(Dataset, DatasetVersion.dataset_id == Dataset.id)
        .join(Project, Dataset.project_id == Project.id)
        .where(Project.organization_id.in_(org_ids))
        .order_by(SynthesisRun.created_at.desc())
        .limit(limit)
    ).all()


@router.get("/synthesis-runs/{run_id}", response_model=SynthesisRunRead)
def get_synthesis_run_detail(
    run_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    authorize_synthesis_run(db, current_user, run_id, READ_ROLES)
    return get_synthesis_run(run_id, db)


@router.get("/synthesis-runs/{run_id}/download")
def download_synthetic_dataset(
    run_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    authorize_synthesis_run(db, current_user, run_id, READ_ROLES)
    path, filename = get_synthetic_artifact_path(run_id, db)
    return FileResponse(
        path=path,
        filename=filename,
        media_type="application/octet-stream",
    )
