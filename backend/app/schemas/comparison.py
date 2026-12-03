import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel


class FidelitySummary(BaseModel):
    evaluation_id: uuid.UUID
    overall_score: float | None
    numerical_similarity: float | None = None
    categorical_similarity: float | None = None
    correlation_similarity: float | None = None
    missingness_similarity: float | None = None


class UtilitySummary(BaseModel):
    utility_id: uuid.UUID
    utility_score: float | None
    tstr_to_trtr_ratio: float | None
    task_type: str
    target_column: str
    model_family: str


class PrivacySummary(BaseModel):
    privacy_id: uuid.UUID
    risk_indicators: dict[str, str] | None = None
    mia_roc_auc: float | None = None
    mia_advantage: float | None = None
    nn_exact_match_rate: float | None = None
    nn_close_match_rate: float | None = None
    nn_min_dcr: float | None = None
    attr_max_advantage: float | None = None


class ExperimentComparisonItem(BaseModel):
    synthesis_run_id: uuid.UUID
    dataset_version_id: uuid.UUID
    algorithm: str
    requested_rows: int
    generated_rows: int | None
    configuration: dict[str, Any]
    created_at: datetime
    fidelity: FidelitySummary | None = None
    utility: UtilitySummary | None = None
    privacy: PrivacySummary | None = None
    selected_privacy_risk: float | None = None
    is_complete_for_tradeoff: bool = False
    is_pareto_optimal: bool = False
    dominated_by: list[str] = []


class ComparisonResponse(BaseModel):
    dataset_id: uuid.UUID
    version_number: int
    dataset_version_id: uuid.UUID
    privacy_axis: str
    privacy_axis_label: str
    supported_privacy_axes: dict[str, str]
    total_runs: int
    comparable_runs: int
    pareto_frontier_ids: list[str]
    items: list[ExperimentComparisonItem]
    warnings: list[str]
    privacy_notice: str = (
        "Observed trade-offs reflect empirical attack indicators and ML utility; "
        "they do not establish differential privacy."
    )
