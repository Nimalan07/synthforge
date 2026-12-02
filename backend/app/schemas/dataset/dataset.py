import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class DatasetVersionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    dataset_id: uuid.UUID
    version_number: int
    original_filename: str
    file_format: str
    file_size_bytes: int
    sha256_hash: str
    row_count: int
    column_count: int
    created_at: datetime


class DatasetRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    name: str
    original_filename: str
    file_format: str
    file_size_bytes: int
    row_count: int | None
    column_count: int | None
    created_at: datetime
