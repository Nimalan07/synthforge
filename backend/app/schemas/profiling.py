import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class ProfilingMetricRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    metric_name: str
    metric_value: float | None
    metric_details: dict[str, Any] | None
    created_at: datetime


class ProfilingRunSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    dataset_version_id: uuid.UUID
    status: str
    error_message: str | None
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime


class ProfilingRunDetail(ProfilingRunSummary):
    report: dict[str, Any] | None = None
    metrics: list[ProfilingMetricRead] = []
