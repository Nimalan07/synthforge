import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class DPSynthesisRequestPayload(BaseModel):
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


class DPSynthesisRunRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    dataset_version_id: uuid.UUID
    algorithm: str
    status: str
    dp_status: str
    configuration: dict[str, Any]
    requested_epsilon: float
    achieved_epsilon: float | None
    delta: float
    noise_multiplier: float | None
    max_grad_norm: float
    training_steps: int | None
    requested_rows: int
    generated_rows: int | None
    artifact_format: str | None
    accountant_metadata: dict[str, Any] | None
    assumptions: list[str] | None
    error_message: str | None
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime
