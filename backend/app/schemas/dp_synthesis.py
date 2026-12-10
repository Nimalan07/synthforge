import math
import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator
from synthforge_engine.differential_privacy.schemas import (
    MAX_DP_BATCH_SIZE,
    MAX_DP_EPOCHS,
    MAX_DP_EPSILON,
    MAX_DP_GRAD_NORM,
    MAX_DP_LATENT_DIM,
    MAX_DP_LEARNING_RATE,
    MAX_DP_ROWS,
    MIN_DP_DELTA,
    MIN_DP_EPSILON,
    MIN_DP_GRAD_NORM,
    MIN_DP_LATENT_DIM,
    MIN_DP_LEARNING_RATE,
)


class DPSynthesisRequestPayload(BaseModel):
    num_rows: int = Field(gt=0, le=MAX_DP_ROWS)
    target_epsilon: float = Field(default=5.0, ge=MIN_DP_EPSILON, le=MAX_DP_EPSILON)
    delta: float = Field(default=1e-5, ge=MIN_DP_DELTA, lt=1.0)
    max_grad_norm: float = Field(default=1.0, ge=MIN_DP_GRAD_NORM, le=MAX_DP_GRAD_NORM)
    epochs: int = Field(default=20, gt=0, le=MAX_DP_EPOCHS)
    batch_size: int = Field(default=64, ge=1, le=MAX_DP_BATCH_SIZE)
    learning_rate: float = Field(
        default=0.001, ge=MIN_DP_LEARNING_RATE, le=MAX_DP_LEARNING_RATE
    )
    latent_dim: int = Field(default=16, ge=MIN_DP_LATENT_DIM, le=MAX_DP_LATENT_DIM)
    random_seed: int = 42
    secure_mode: bool = False
    numerical_bounds: dict[str, tuple[float, float]] = Field(default_factory=dict)
    categorical_vocabularies: dict[str, list[str]] = Field(default_factory=dict)
    exclude_identifiers: bool = True
    output_format: Literal["parquet", "csv"] = "parquet"
    max_cumulative_epsilon: float | None = Field(
        default=None, ge=MIN_DP_EPSILON, le=100.0
    )
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)

    @field_validator("numerical_bounds")
    @classmethod
    def _validate_numerical_bounds(
        cls, value: dict[str, tuple[float, float]]
    ) -> dict[str, tuple[float, float]]:
        for col, bounds in value.items():
            if (
                not math.isfinite(bounds[0])
                or not math.isfinite(bounds[1])
                or bounds[0] >= bounds[1]
            ):
                raise ValueError(
                    f"Invalid bounds for '{col}': expected finite (min, max) with min < max"
                )
        return value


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
    idempotency_key: str | None = None
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime


class DPDatasetVersionBudgetRead(BaseModel):
    dataset_id: uuid.UUID
    dataset_version_id: uuid.UUID
    version_number: int
    successful_releases: int
    pending_reservations: int
    reserved_epsilon: float
    cumulative_epsilon: float | None
    cumulative_delta: float | None
    composition_method: Literal[
        "none",
        "opacus_rdp_replay",
        "sequential_basic_fallback",
        "unavailable",
    ]
    accountant_compatible: bool
    reliable: bool
    assumptions: list[str]
    warnings: list[str]
