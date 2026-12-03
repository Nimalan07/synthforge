import importlib.util
from dataclasses import dataclass, field
from typing import Any

import pandas as pd

MAX_DP_ROWS = 500_000
MAX_DP_EPOCHS = 500


@dataclass
class DPConfig:
    num_rows: int | None = None
    target_epsilon: float = 5.0
    delta: float = 1e-5
    max_grad_norm: float = 1.0
    epochs: int = 20
    batch_size: int = 64
    learning_rate: float = 0.001
    latent_dim: int = 16
    random_seed: int = 42
    secure_mode: bool = False
    numerical_bounds: dict[str, tuple[float, float]] = field(default_factory=dict)
    categorical_vocabularies: dict[str, list[str]] = field(default_factory=dict)
    exclude_identifiers: bool = True
    output_format: str = "parquet"

    def __post_init__(self) -> None:
        if self.num_rows is not None and (
            self.num_rows <= 0 or self.num_rows > MAX_DP_ROWS
        ):
            raise ValueError(f"num_rows must be between 1 and {MAX_DP_ROWS}")
        if self.target_epsilon <= 0:
            raise ValueError("target_epsilon must be positive")
        if not (0.0 < self.delta < 1.0):
            raise ValueError("delta must be strictly between 0 and 1")
        if self.max_grad_norm <= 0:
            raise ValueError("max_grad_norm must be positive")
        if self.epochs <= 0 or self.epochs > MAX_DP_EPOCHS:
            raise ValueError(f"epochs must be between 1 and {MAX_DP_EPOCHS}")
        if self.batch_size <= 0:
            raise ValueError("batch_size must be positive")
        if self.learning_rate <= 0:
            raise ValueError("learning_rate must be positive")
        if self.latent_dim < 2:
            raise ValueError("latent_dim must be at least 2")
        self.output_format = self.output_format.lower()
        if self.output_format not in {"parquet", "csv"}:
            raise ValueError(f"Unsupported output_format: {self.output_format}")
        if self.secure_mode and importlib.util.find_spec("torchcsprng") is None:
            raise ValueError(
                "secure_mode=True requires torchcsprng, which is not installed in this environment"
            )
        for col, bounds in self.numerical_bounds.items():
            if len(bounds) != 2 or bounds[0] >= bounds[1]:
                raise ValueError(
                    f"Invalid bounds for '{col}': expected (min, max) with min < max"
                )


@dataclass
class DPSynthesisResult:
    synthetic_df: pd.DataFrame
    metadata: dict[str, Any] = field(default_factory=dict)
