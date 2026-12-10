import importlib.util
from dataclasses import dataclass, field
import math
from typing import Any

import pandas as pd

MAX_DP_ROWS = 500_000
MAX_DP_EPOCHS = 500
MIN_DP_EPSILON = 0.01
MAX_DP_EPSILON = 50.0
MIN_DP_DELTA = 1e-12
MIN_DP_GRAD_NORM = 0.01
MAX_DP_GRAD_NORM = 100.0
MAX_DP_BATCH_SIZE = 4096
MIN_DP_LEARNING_RATE = 1e-6
MAX_DP_LEARNING_RATE = 1.0
MIN_DP_LATENT_DIM = 2
MAX_DP_LATENT_DIM = 256
MAX_DP_EPSILON_TOLERANCE = 0.1
VALID_PUBLIC_SCHEMA_TYPES = {
    "numerical",
    "integer",
    "categorical",
    "boolean",
    "identifier",
    "excluded",
}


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
    deterministic_noise: bool = False
    secure_mode: bool = False
    epsilon_tolerance: float = 1e-6
    numerical_bounds: dict[str, tuple[float, float]] = field(default_factory=dict)
    categorical_vocabularies: dict[str, list[str]] = field(default_factory=dict)
    public_schema: dict[str, str] | None = None
    strict_public_metadata: bool = False
    exclude_identifiers: bool = True
    output_format: str = "parquet"

    def __post_init__(self) -> None:
        if self.num_rows is not None:
            if isinstance(self.num_rows, bool) or not isinstance(self.num_rows, int):
                raise ValueError("num_rows must be an integer")
            if self.num_rows <= 0 or self.num_rows > MAX_DP_ROWS:
                raise ValueError(f"num_rows must be between 1 and {MAX_DP_ROWS}")
        if (
            isinstance(self.target_epsilon, bool)
            or not isinstance(self.target_epsilon, (int, float))
            or not math.isfinite(float(self.target_epsilon))
            or not (MIN_DP_EPSILON <= float(self.target_epsilon) <= MAX_DP_EPSILON)
        ):
            raise ValueError(
                f"target_epsilon must be finite and between {MIN_DP_EPSILON} and {MAX_DP_EPSILON}"
            )
        if (
            isinstance(self.delta, bool)
            or not isinstance(self.delta, (int, float))
            or not math.isfinite(float(self.delta))
            or not (MIN_DP_DELTA <= float(self.delta) < 1.0)
        ):
            raise ValueError(
                f"delta must be finite and in [{MIN_DP_DELTA}, 1.0)"
            )
        if (
            isinstance(self.max_grad_norm, bool)
            or not isinstance(self.max_grad_norm, (int, float))
            or not math.isfinite(float(self.max_grad_norm))
            or not (MIN_DP_GRAD_NORM <= float(self.max_grad_norm) <= MAX_DP_GRAD_NORM)
        ):
            raise ValueError(
                f"max_grad_norm must be finite and between {MIN_DP_GRAD_NORM} and {MAX_DP_GRAD_NORM}"
            )
        if isinstance(self.epochs, bool) or not isinstance(self.epochs, int):
            raise ValueError("epochs must be an integer")
        if self.epochs <= 0 or self.epochs > MAX_DP_EPOCHS:
            raise ValueError(f"epochs must be between 1 and {MAX_DP_EPOCHS}")
        if isinstance(self.batch_size, bool) or not isinstance(self.batch_size, int):
            raise ValueError("batch_size must be an integer")
        if self.batch_size <= 0 or self.batch_size > MAX_DP_BATCH_SIZE:
            raise ValueError(
                f"batch_size must be between 1 and {MAX_DP_BATCH_SIZE}"
            )
        if (
            isinstance(self.learning_rate, bool)
            or not isinstance(self.learning_rate, (int, float))
            or not math.isfinite(float(self.learning_rate))
            or not (MIN_DP_LEARNING_RATE <= float(self.learning_rate) <= MAX_DP_LEARNING_RATE)
        ):
            raise ValueError(
                f"learning_rate must be finite and between {MIN_DP_LEARNING_RATE} and {MAX_DP_LEARNING_RATE}"
            )
        if isinstance(self.latent_dim, bool) or not isinstance(self.latent_dim, int):
            raise ValueError("latent_dim must be an integer")
        if self.latent_dim < MIN_DP_LATENT_DIM or self.latent_dim > MAX_DP_LATENT_DIM:
            raise ValueError(
                f"latent_dim must be between {MIN_DP_LATENT_DIM} and {MAX_DP_LATENT_DIM}"
            )
        if (
            isinstance(self.epsilon_tolerance, bool)
            or not isinstance(self.epsilon_tolerance, (int, float))
            or not math.isfinite(float(self.epsilon_tolerance))
            or not (0.0 <= float(self.epsilon_tolerance) <= MAX_DP_EPSILON_TOLERANCE)
        ):
            raise ValueError(
                f"epsilon_tolerance must be finite and between 0.0 and {MAX_DP_EPSILON_TOLERANCE}"
            )
        self.output_format = self.output_format.lower()
        if self.output_format not in {"parquet", "csv"}:
            raise ValueError(f"Unsupported output_format: {self.output_format}")
        if self.secure_mode and importlib.util.find_spec("torchcsprng") is None:
            raise ValueError(
                "secure_mode=True requires torchcsprng, which is not installed in this environment"
            )
        if self.public_schema is not None:
            normalized_schema: dict[str, str] = {}
            for col, col_type in self.public_schema.items():
                norm_type = str(col_type).lower().strip()
                if norm_type not in VALID_PUBLIC_SCHEMA_TYPES:
                    raise ValueError(
                        f"Unsupported public_schema type '{col_type}' for column '{col}'"
                    )
                normalized_schema[str(col)] = norm_type
            self.public_schema = normalized_schema
        if self.strict_public_metadata and not self.public_schema:
            raise ValueError(
                "strict_public_metadata=True requires an explicit public_schema"
            )
        for col, bounds in self.numerical_bounds.items():
            if (
                len(bounds) != 2
                or not math.isfinite(float(bounds[0]))
                or not math.isfinite(float(bounds[1]))
                or bounds[0] >= bounds[1]
            ):
                raise ValueError(
                    f"Invalid bounds for '{col}': expected finite (min, max) with min < max"
                )


@dataclass
class DPSynthesisResult:
    synthetic_df: pd.DataFrame
    metadata: dict[str, Any] = field(default_factory=dict)
