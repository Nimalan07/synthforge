import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.auth import READ_ROLES, WRITE_ROLES, get_current_user
from app.core.database import get_db
from app.core.tenant import authorize_dataset_version, authorize_profiling_run
from app.models import User
from app.schemas.profiling import ProfilingRunDetail, ProfilingRunSummary
from app.services.profiling_service import (
    get_profiling_run,
    list_profiling_runs,
    run_profiling_for_version,
)

router = APIRouter(tags=["Profiling"])


@router.post(
    "/datasets/{dataset_id}/versions/{version_number}/profile",
    response_model=ProfilingRunDetail,
    status_code=201,
)
def profile_dataset_version(
    dataset_id: uuid.UUID,
    version_number: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    authorize_dataset_version(db, current_user, dataset_id, version_number, WRITE_ROLES)
    return run_profiling_for_version(dataset_id, version_number, db)


@router.get(
    "/datasets/{dataset_id}/versions/{version_number}/profiles",
    response_model=list[ProfilingRunSummary],
)
def get_version_profiling_runs(
    dataset_id: uuid.UUID,
    version_number: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    authorize_dataset_version(db, current_user, dataset_id, version_number, READ_ROLES)
    return list_profiling_runs(dataset_id, version_number, db)


@router.get(
    "/profiling-runs/{run_id}",
    response_model=ProfilingRunDetail,
)
def get_profiling_run_detail(
    run_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    authorize_profiling_run(db, current_user, run_id, READ_ROLES)
    return get_profiling_run(run_id, db)
