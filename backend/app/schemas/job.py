import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class SynthesisJobCreate(BaseModel):
    dataset_id: uuid.UUID
    version_number: int = Field(ge=1)
    organization_id: uuid.UUID | None = None
    algorithm: str = Field(min_length=1, max_length=60)
    num_rows: int = Field(gt=0, le=1_000_000)
    random_seed: int | None = None
    parameters: dict[str, Any] = Field(default_factory=dict)
    output_format: Literal["parquet", "csv"] = "parquet"


class EvaluationJobCreate(BaseModel):
    synthesis_run_id: uuid.UUID
    evaluation_type: Literal["fidelity", "utility", "privacy"]
    organization_id: uuid.UUID | None = None
    configuration: dict[str, Any] = Field(default_factory=dict)


class JobSubmitResponse(BaseModel):
    job_id: uuid.UUID
    celery_task_id: str | None
    job_type: str
    evaluation_type: str | None = None
    status: str


class JobStatusResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    job_id: uuid.UUID
    celery_task_id: str | None
    job_type: str
    evaluation_type: str | None = None
    status: str
    progress: float | None = None
    result: dict[str, Any] | None = None
    error_message: str | None = None
    organization_id: uuid.UUID | None = None
    dataset_id: uuid.UUID
    dataset_version_id: uuid.UUID
    synthesis_run_id: uuid.UUID | None = None
    evaluation_run_id: uuid.UUID | None = None
    utility_evaluation_run_id: uuid.UUID | None = None
    privacy_evaluation_run_id: uuid.UUID | None = None
    created_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None
