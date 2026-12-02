import uuid

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models import Dataset, DatasetVersion
from app.schemas.dataset import DatasetRead, DatasetVersionRead
from app.services.dataset.manager import (
    create_dataset,
    create_dataset_version,
)
from app.storage.local import LocalStorage

router = APIRouter(tags=["Datasets"])
storage = LocalStorage()


@router.post(
    "/projects/{project_id}/datasets",
    response_model=DatasetRead,
    status_code=201,
)
async def upload_dataset(
    project_id: uuid.UUID,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    return await create_dataset(project_id, file, db)


@router.post(
    "/datasets/{dataset_id}/versions",
    response_model=DatasetVersionRead,
    status_code=201,
)
async def upload_dataset_version(
    dataset_id: uuid.UUID,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    return await create_dataset_version(dataset_id, file, db)


@router.get(
    "/projects/{project_id}/datasets",
    response_model=list[DatasetRead],
)
def list_datasets(
    project_id: uuid.UUID,
    db: Session = Depends(get_db),
):
    return db.scalars(
        select(Dataset)
        .where(Dataset.project_id == project_id)
        .order_by(Dataset.created_at.desc())
    ).all()


@router.get(
    "/datasets/{dataset_id}",
    response_model=DatasetRead,
)
def get_dataset(
    dataset_id: uuid.UUID,
    db: Session = Depends(get_db),
):
    dataset = db.get(Dataset, dataset_id)
    if dataset is None:
        raise HTTPException(
            status_code=404,
            detail="Dataset not found",
        )
    return dataset


@router.get(
    "/datasets/{dataset_id}/versions",
    response_model=list[DatasetVersionRead],
)
def list_dataset_versions(
    dataset_id: uuid.UUID,
    db: Session = Depends(get_db),
):
    dataset = db.get(Dataset, dataset_id)
    if dataset is None:
        raise HTTPException(
            status_code=404,
            detail="Dataset not found",
        )
    return db.scalars(
        select(DatasetVersion)
        .where(DatasetVersion.dataset_id == dataset_id)
        .order_by(DatasetVersion.version_number.desc())
    ).all()


@router.get(
    "/datasets/{dataset_id}/versions/{version_number}/download",
)
def download_dataset_version(
    dataset_id: uuid.UUID,
    version_number: int,
    db: Session = Depends(get_db),
):
    version = db.scalar(
        select(DatasetVersion).where(
            DatasetVersion.dataset_id == dataset_id,
            DatasetVersion.version_number == version_number,
        )
    )
    if version is None:
        raise HTTPException(
            status_code=404,
            detail="Dataset version not found",
        )

    path = storage.get_path(version.storage_key)
    if not path.is_file():
        raise HTTPException(
            status_code=404,
            detail="Stored dataset file not found",
        )

    return FileResponse(
        path=path,
        filename=version.original_filename,
        media_type="application/octet-stream",
    )
