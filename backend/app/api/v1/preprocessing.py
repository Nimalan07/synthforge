import uuid

from fastapi import APIRouter, Body, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.auth import READ_ROLES, WRITE_ROLES, get_current_user
from app.core.database import get_db
from app.core.tenant import authorize_dataset_version, authorize_preprocessing_run
from app.models import User
from app.schemas.preprocessing import PreprocessingRequest, PreprocessingRunRead
from app.services import preprocessing_service
from app.services.preprocessing_service import (
    get_preprocessing_run,
    list_preprocessing_runs,
    run_preprocessing_for_version,
)
from app.storage import build_artifact_download_response

router = APIRouter(tags=["Preprocessing"])


@router.post(
    "/datasets/{dataset_id}/versions/{version_number}/preprocess",
    response_model=PreprocessingRunRead,
    status_code=201,
)
def preprocess_dataset_version(
    dataset_id: uuid.UUID,
    version_number: int,
    payload: PreprocessingRequest = Body(default_factory=PreprocessingRequest),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    authorize_dataset_version(db, current_user, dataset_id, version_number, WRITE_ROLES)
    return run_preprocessing_for_version(dataset_id, version_number, payload, db)


@router.get(
    "/datasets/{dataset_id}/versions/{version_number}/preprocessing-runs",
    response_model=list[PreprocessingRunRead],
)
def get_version_preprocessing_runs(
    dataset_id: uuid.UUID,
    version_number: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    authorize_dataset_version(db, current_user, dataset_id, version_number, READ_ROLES)
    return list_preprocessing_runs(dataset_id, version_number, db)


@router.get(
    "/preprocessing-runs/{run_id}",
    response_model=PreprocessingRunRead,
)
def get_preprocessing_run_detail(
    run_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    authorize_preprocessing_run(db, current_user, run_id, READ_ROLES)
    return get_preprocessing_run(run_id, db)


@router.get("/preprocessing-runs/{run_id}/download")
def download_preprocessed_dataset(
    run_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    authorize_preprocessing_run(db, current_user, run_id, READ_ROLES)
    run = get_preprocessing_run(run_id, db)
    if run.status != "succeeded" or not run.output_storage_key:
        raise HTTPException(
            status_code=404,
            detail="Processed dataset artifact not available",
        )
    filename = f"preprocessed_{run.id}.{run.output_format or 'parquet'}"
    return build_artifact_download_response(
        preprocessing_service.storage,
        run.output_storage_key,
        filename,
        "Stored processed file not found",
    )
