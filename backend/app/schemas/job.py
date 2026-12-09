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


class DPSynthesisJobCreate(BaseModel):
    dataset_id: uuid.UUID
    version_number: int = Field(ge=1)
    organization_id: uuid.UUID | None = None
    num_rows: int = Field(gt=0, le=500_000)
    target_epsilon: float = Field(default=5.0, gt=0.0)
    delta: float = Field(default=1e-5, gt=0.0, lt=1.0)
    max_grad_norm: float = Field(default=1.0, gt=0.0)
    epochs: int = Field(default=20, gt=0, le=500)
    batch_size: int = Field(default=64, gt=0)
    learning_rate: float = Field(default=0.001, gt=0.0)
    latent_dim: int = Field(default=16, ge=2)
    random_seed: int = 42
    secure_mode: bool = False
    numerical_bounds: dict[str, tuple[float, float]] = Field(default_factory=dict)
    categorical_vocabularies: dict[str, list[str]] = Field(default_factory=dict)
    exclude_identifiers: bool = True
    output_format: Literal["parquet", "csv"] = "parquet"
    max_cumulative_epsilon: float | None = Field(default=None, gt=0.0)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)


class JobSubmitResponse(BaseModel):
    job_id: uuid.UUID
    celery_task_id: str | None
    job_type: str
    evaluation_type: str | None = None
    dp_synthesis_run_id: uuid.UUID | None = None
    status: str


class JobStatusResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    job_id: uuid.UUID
    celery_task_id: str | None
    job_type: str
    evaluation_type: str | None = None
    status: str
    progress: int = 0
    current_stage: str | None = None
    retry_count: int = 0
    idempotency_key: str | None = None
    result: dict[str, Any] | None = None
    error_message: str | None = None
    user_id: uuid.UUID | None = None
    organization_id: uuid.UUID | None = None
    project_id: uuid.UUID | None = None
    dataset_id: uuid.UUID
    dataset_version_id: uuid.UUID
    synthesis_run_id: uuid.UUID | None = None
    dp_synthesis_run_id: uuid.UUID | None = None
    evaluation_run_id: uuid.UUID | None = None
    utility_evaluation_run_id: uuid.UUID | None = None
    privacy_evaluation_run_id: uuid.UUID | None = None
    created_at: datetime
    started_at: datetime | None = None
    last_heartbeat_at: datetime | None = None
    completed_at: datetime | None = None
