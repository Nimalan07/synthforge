import uuid
from pathlib import Path

from fastapi import HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Dataset, DatasetVersion, Project
from app.services.dataset.service import inspect_upload
from app.storage import ConfiguredStorageProxy, safe_delete_storage

storage = ConfiguredStorageProxy()


async def create_dataset(
    project_id: uuid.UUID,
    upload: UploadFile,
    db: Session,
) -> Dataset:
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(
            status_code=404,
            detail="Project not found",
        )

    info = await inspect_upload(upload)
    safe_filename = info["sanitized_filename"]
    storage_key = f"datasets/{uuid.uuid4()}.{info['file_format']}"

    saved_remote = False
    try:
        storage.save(info["temp_path"], storage_key)
        saved_remote = True

        dataset = Dataset(
            project_id=project_id,
            name=(Path(safe_filename).stem or "dataset")[:255],
            original_filename=safe_filename,
            storage_key=storage_key,
            file_format=info["file_format"],
            file_size_bytes=info["file_size_bytes"],
            row_count=info["row_count"],
            column_count=info["column_count"],
        )
        db.add(dataset)
        db.flush()

        version = DatasetVersion(
            dataset_id=dataset.id,
            version_number=1,
            original_filename=safe_filename,
            storage_key=storage_key,
            file_format=info["file_format"],
            file_size_bytes=info["file_size_bytes"],
            sha256_hash=info["sha256_hash"],
            row_count=info["row_count"],
            column_count=info["column_count"],
        )
        db.add(version)
        db.commit()
        db.refresh(dataset)
        return dataset
    except Exception:
        db.rollback()
        if saved_remote:
            safe_delete_storage(storage, storage_key, context="create_dataset")
        raise
    finally:
        info["temp_path"].unlink(missing_ok=True)


async def create_dataset_version(
    dataset_id: uuid.UUID,
    upload: UploadFile,
    db: Session,
) -> DatasetVersion:
    dataset = db.get(Dataset, dataset_id)
    if dataset is None:
        raise HTTPException(
            status_code=404,
            detail="Dataset not found",
        )

    info = await inspect_upload(upload)
    safe_filename = info["sanitized_filename"]
    storage_key = f"datasets/{uuid.uuid4()}.{info['file_format']}"

    saved_remote = False
    try:
        storage.save(info["temp_path"], storage_key)
        saved_remote = True

        locked_dataset = db.scalar(
            select(Dataset)
            .where(Dataset.id == dataset_id)
            .with_for_update()
        )
        latest_version = db.scalar(
            select(DatasetVersion.version_number)
            .where(DatasetVersion.dataset_id == dataset_id)
            .order_by(DatasetVersion.version_number.desc())
            .limit(1)
        )
        next_version = (latest_version or 0) + 1

        version = DatasetVersion(
            dataset_id=dataset_id,
            version_number=next_version,
            original_filename=safe_filename,
            storage_key=storage_key,
            file_format=info["file_format"],
            file_size_bytes=info["file_size_bytes"],
            sha256_hash=info["sha256_hash"],
            row_count=info["row_count"],
            column_count=info["column_count"],
        )
        db.add(version)

        locked_dataset.original_filename = safe_filename
        locked_dataset.storage_key = storage_key
        locked_dataset.file_format = info["file_format"]
        locked_dataset.file_size_bytes = info["file_size_bytes"]
        locked_dataset.row_count = info["row_count"]
        locked_dataset.column_count = info["column_count"]

        db.commit()
        db.refresh(version)
        return version
    except Exception:
        db.rollback()
        if saved_remote:
            safe_delete_storage(storage, storage_key, context="create_dataset_version")
        raise
    finally:
        info["temp_path"].unlink(missing_ok=True)
