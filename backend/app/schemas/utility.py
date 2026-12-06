import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class UtilityEvaluationRequest(BaseModel):
    target_column: str = Field(min_length=1, max_length=255)
    task_type: Literal["auto", "classification", "regression"] = "auto"
    test_size: float = Field(default=0.2, ge=0.05, le=0.5)
    random_seed: int = 42
    model_family: Literal["random_forest", "linear"] = "random_forest"
    n_splits: int = Field(default=1, ge=1, le=30)
    seeds: list[int] | None = None

    @model_validator(mode="after")
    def validate_repeated_config(self) -> "UtilityEvaluationRequest":
        if self.seeds is not None:
            if len(self.seeds) == 0:
                raise ValueError("seeds cannot be empty when provided")
            if len(self.seeds) != self.n_splits:
                raise ValueError(
                    f"Length of seeds ({len(self.seeds)}) must match n_splits ({self.n_splits})"
                )
            if len(set(self.seeds)) != len(self.seeds):
                raise ValueError("seeds must not contain duplicate values")
        return self


class UtilityEvaluationRunRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    synthesis_run_id: uuid.UUID
    target_column: str
    task_type: str
    model_family: str
    status: str
    utility_score: float | None
    tstr_to_trtr_ratio: float | None
    results: dict[str, Any] | None
    privacy_notice: str = (
        "High downstream ML utility (TSTR) does not establish privacy protection."
    )
    error_message: str | None
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime
