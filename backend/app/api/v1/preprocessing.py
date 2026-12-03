import uuid

from fastapi import APIRouter, Body, Depends
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.preprocessing import PreprocessingRequest, PreprocessingRunRead
from app.services.preprocessing_service import (
    get_preprocessing_run,
    get_processed_artifact_path,
    list_preprocessing_runs,
    run_preprocessing_for_version,
)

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
    db: Session = Depends(get_db),
):
    return run_preprocessing_for_version(dataset_id, version_number, payload, db)


@router.get(
    "/datasets/{dataset_id}/versions/{version_number}/preprocessing-runs",
    response_model=list[PreprocessingRunRead],
)
def get_version_preprocessing_runs(
    dataset_id: uuid.UUID,
    version_number: int,
    db: Session = Depends(get_db),
):
    return list_preprocessing_runs(dataset_id, version_number, db)


@router.get(
    "/preprocessing-runs/{run_id}",
    response_model=PreprocessingRunRead,
)
def get_preprocessing_run_detail(
    run_id: uuid.UUID,
    db: Session = Depends(get_db),
):
    return get_preprocessing_run(run_id, db)


@router.get("/preprocessing-runs/{run_id}/download")
def download_preprocessed_dataset(
    run_id: uuid.UUID,
    db: Session = Depends(get_db),
):
    path, filename = get_processed_artifact_path(run_id, db)
    return FileResponse(
        path=path,
        filename=filename,
        media_type="application/octet-stream",
    )
