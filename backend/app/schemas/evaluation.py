import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class EvaluationRunRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    synthesis_run_id: uuid.UUID
    status: str
    overall_score: float | None
    results: dict[str, Any] | None
    metrics: dict[str, Any] | None = None
    privacy_notice: str = "Statistical fidelity does not establish privacy protection."
    error_message: str | None
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime
