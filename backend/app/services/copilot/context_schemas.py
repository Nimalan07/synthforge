from typing import Any

from pydantic import BaseModel, Field


class ExperimentMetadata(BaseModel):
    synthesis_run_id: str | None = None
    dp_run_id: str | None = None
    organization_id: str
    dataset_id: str
    dataset_name: str
    dataset_version_id: str
    dataset_version: int
    algorithm: str
    status: str
    requested_rows: int
    generated_rows: int | None = None
    parameters: dict[str, Any] = Field(default_factory=dict)


class ColumnFidelityFinding(BaseModel):
    column: str
    score: float | None = None
    ks_statistic: float | None = None
    wasserstein_distance: float | None = None
    tvd: float | None = None
    category_coverage: float | None = None
    missing_categories_count: int | None = None


class FidelityContext(BaseModel):
    evaluation_run_id: str | None = None
    status: str | None = None
    overall_score: float | None = None
    numerical_similarity: float | None = None
    categorical_similarity: float | None = None
    correlation_similarity: float | None = None
    missingness_similarity: float | None = None
    correlation_mean_abs_diff: float | None = None
    weakest_numerical_columns: list[ColumnFidelityFinding] = Field(
        default_factory=list
    )
    weakest_categorical_columns: list[ColumnFidelityFinding] = Field(
        default_factory=list
    )
    privacy_notice: str = "Statistical fidelity does not establish privacy protection."


class UtilityContext(BaseModel):
    utility_evaluation_run_id: str | None = None
    status: str | None = None
    target_column: str | None = None
    task_type: str | None = None
    model_family: str | None = None
    primary_metric: str | None = None
    utility_score: float | None = None
    tstr_to_trtr_ratio: float | None = None
    trtr_metrics: dict[str, float | None] = Field(default_factory=dict)
    tstr_metrics: dict[str, float | None] = Field(default_factory=dict)
    real_train_rows: int | None = None
    real_test_rows: int | None = None
    synthetic_train_rows: int | None = None
    privacy_notice: str = (
        "High downstream ML utility (TSTR) does not establish privacy protection."
    )


class AttributeInferenceFinding(BaseModel):
    attribute: str
    applicable: bool = False
    task_type: str | None = None
    metric: str | None = None
    attack_score: float | None = None
    baseline_score: float | None = None
    inference_advantage: float | None = None
    risk_indicator: str | None = None


class PrivacyContext(BaseModel):
    privacy_evaluation_run_id: str | None = None
    status: str | None = None
    mia_applicable: bool | None = None
    mia_roc_auc: float | None = None
    mia_attack_accuracy: float | None = None
    mia_attack_advantage: float | None = None
    mia_risk_indicator: str | None = None
    nn_applicable: bool | None = None
    nn_close_match_rate: float | None = None
    nn_exact_match_rate: float | None = None
    nn_min_dcr: float | None = None
    nn_median_dcr: float | None = None
    nn_dcr_split_ratio: float | None = None
    nn_risk_indicator: str | None = None
    attribute_inference: list[AttributeInferenceFinding] = Field(
        default_factory=list
    )
    risk_indicators: dict[str, str] | None = None
    limitations: list[str] = Field(default_factory=list)
    privacy_notice: str = (
        "Observed attack metrics measure empirical risk indicators; "
        "they do not establish differential privacy or guarantee safety."
    )


class DifferentialPrivacyContext(BaseModel):
    verified: bool = False
    dp_status: str | None = None
    requested_epsilon: float | None = None
    achieved_epsilon: float | None = None
    delta: float | None = None
    noise_multiplier: float | None = None
    max_grad_norm: float | None = None
    training_steps: int | None = None
    accountant_type: str | None = None
    secure_rng: bool | None = None
    assumptions: list[str] = Field(default_factory=list)


class ExperimentContext(BaseModel):
    experiment: ExperimentMetadata
    fidelity: FidelityContext | None = None
    utility: UtilityContext | None = None
    privacy: PrivacyContext | None = None
    differential_privacy: DifferentialPrivacyContext = Field(
        default_factory=DifferentialPrivacyContext
    )
    warnings: list[str] = Field(default_factory=list)
