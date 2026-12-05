from dataclasses import dataclass, field
from typing import Any


@dataclass
class SynthesisTrackingPayload:
    synthesis_run_id: str
    dataset_id: str
    dataset_version: int
    algorithm: str
    requested_rows: int
    generated_rows: int | None
    duration_seconds: float
    status: str
    configuration: dict[str, Any] = field(default_factory=dict)
    error_message: str | None = None


@dataclass
class DPTrackingPayload:
    dp_run_id: str
    dataset_id: str
    dataset_version: int
    requested_rows: int
    generated_rows: int | None
    duration_seconds: float
    status: str
    dp_status: str
    requested_epsilon: float
    achieved_epsilon: float | None
    delta: float
    noise_multiplier: float | None
    max_grad_norm: float
    sample_rate: float | None
    training_steps: int | None
    accountant_type: str | None
    secure_rng: bool
    adjacency: str = "add_remove_one"
    privacy_unit: str = "one_record"
    error_message: str | None = None
