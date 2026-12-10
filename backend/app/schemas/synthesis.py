import math
import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class AlgorithmInfo(BaseModel):
    name: str
    display_name: str
    status: str
    description: str
    privacy_notice: str


class SynthesisRequestPayload(BaseModel):
    algorithm: str = Field(min_length=1, max_length=60)
    num_rows: int = Field(gt=0, le=1_000_000)
    random_seed: int | None = None
    parameters: dict[str, Any] = Field(default_factory=dict)
    output_format: Literal["parquet", "csv"] = "parquet"

    @field_validator("parameters")
    @classmethod
    def _validate_finite_parameters(cls, value: dict[str, Any]) -> dict[str, Any]:
        for key, val in value.items():
            if isinstance(val, float) and not math.isfinite(val):
                raise ValueError(f"Parameter '{key}' must be a finite number")
        return value


class SynthesisRunRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    dataset_version_id: uuid.UUID
    algorithm: str
    status: str
    configuration: dict[str, Any]
    requested_rows: int
    generated_rows: int | None
    artifact_format: str | None
    privacy_notice: str | None
    run_metadata: dict[str, Any] | None
    error_message: str | None
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime
