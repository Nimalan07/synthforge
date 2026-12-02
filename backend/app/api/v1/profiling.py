import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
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
    db: Session = Depends(get_db),
):
    return run_profiling_for_version(dataset_id, version_number, db)


@router.get(
    "/datasets/{dataset_id}/versions/{version_number}/profiles",
    response_model=list[ProfilingRunSummary],
)
def get_version_profiling_runs(
    dataset_id: uuid.UUID,
    version_number: int,
    db: Session = Depends(get_db),
):
    return list_profiling_runs(dataset_id, version_number, db)


@router.get(
    "/profiling-runs/{run_id}",
    response_model=ProfilingRunDetail,
)
def get_profiling_run_detail(
    run_id: uuid.UUID,
    db: Session = Depends(get_db),
):
    return get_profiling_run(run_id, db)
