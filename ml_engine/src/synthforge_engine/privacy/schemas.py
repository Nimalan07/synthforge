from dataclasses import dataclass


@dataclass
class PrivacyConfig:
    sensitive_columns: list[str] | None = None
    quasi_identifier_columns: list[str] | None = None
    holdout_ratio: float = 0.3
    calibration_ratio: float = 0.5
    nn_distance_threshold: float = 0.1
    random_seed: int = 42

    def __post_init__(self) -> None:
        if not (0.1 <= self.holdout_ratio <= 0.5):
            raise ValueError("holdout_ratio must be between 0.1 and 0.5")
        if not (0.2 <= self.calibration_ratio <= 0.8):
            raise ValueError("calibration_ratio must be between 0.2 and 0.8")
        if self.nn_distance_threshold <= 0:
            raise ValueError("nn_distance_threshold must be positive")
