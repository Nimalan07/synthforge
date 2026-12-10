import uuid

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import READ_ROLES, WRITE_ROLES, get_current_user
from app.core.database import get_db
from app.core.tenant import (
    authorize_dataset,
    authorize_dataset_version,
    authorize_project,
)
from app.models import Dataset, DatasetVersion, User
from app.schemas.dataset import DatasetRead, DatasetVersionRead
from app.services.dataset.manager import (
    create_dataset,
    create_dataset_version,
)
from app.services.dataset.service import sanitize_filename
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
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    authorize_project(db, current_user, project_id, WRITE_ROLES)
    return await create_dataset(project_id, file, db)


@router.post(
    "/datasets/{dataset_id}/versions",
    response_model=DatasetVersionRead,
    status_code=201,
)
async def upload_dataset_version(
    dataset_id: uuid.UUID,
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    authorize_dataset(db, current_user, dataset_id, WRITE_ROLES)
    return await create_dataset_version(dataset_id, file, db)


@router.get(
    "/projects/{project_id}/datasets",
    response_model=list[DatasetRead],
)
def list_datasets(
    project_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    authorize_project(db, current_user, project_id, READ_ROLES)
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
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    dataset, _ = authorize_dataset(db, current_user, dataset_id, READ_ROLES)
    return dataset


@router.get(
    "/datasets/{dataset_id}/versions",
    response_model=list[DatasetVersionRead],
)
def list_dataset_versions(
    dataset_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    authorize_dataset(db, current_user, dataset_id, READ_ROLES)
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
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    version, _, _ = authorize_dataset_version(
        db, current_user, dataset_id, version_number, READ_ROLES
    )

    path = storage.get_path(version.storage_key)
    if not path.is_file():
        raise HTTPException(
            status_code=404,
            detail="Stored dataset file not found",
        )

    safe_download_name = sanitize_filename(
        version.original_filename, expected_format=version.file_format
    )
    return FileResponse(
        path=path,
        filename=safe_download_name,
        media_type="application/octet-stream",
    )
