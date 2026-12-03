import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class PrivacyEvaluationRequest(BaseModel):
    sensitive_columns: list[str] | None = None
    quasi_identifier_columns: list[str] | None = None
    holdout_ratio: float = Field(default=0.3, ge=0.1, le=0.5)
    calibration_ratio: float = Field(default=0.5, ge=0.2, le=0.8)
    nn_distance_threshold: float = Field(default=0.1, gt=0.0)
    random_seed: int = 42


class PrivacyEvaluationRunRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    synthesis_run_id: uuid.UUID
    status: str
    configuration: dict[str, Any]
    risk_indicators: dict[str, str] | None
    results: dict[str, Any] | None
    privacy_notice: str = (
        "Observed attack metrics measure empirical risk indicators; "
        "they do not establish differential privacy or guarantee safety."
    )
    error_message: str | None
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime
