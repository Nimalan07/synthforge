from dataclasses import dataclass, field
import math
from typing import Any

import pandas as pd

MAX_SYNTHESIS_ROWS = 1_000_000
MAX_CTGAN_EPOCHS = 2000
MAX_BATCH_SIZE = 4096
MAX_CTGAN_PAC = 64
MAX_TVAE_LOSS_FACTOR = 100


def _require_int_in_range(value: Any, name: str, min_val: int, max_val: int) -> None:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an integer")
    if value < min_val or value > max_val:
        raise ValueError(f"{name} must be between {min_val} and {max_val}")


def _require_finite_float_in_range(
    value: Any, name: str, min_val: float, max_val: float
) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite number")
    fval = float(value)
    if not math.isfinite(fval) or fval < min_val or fval > max_val:
        raise ValueError(f"{name} must be finite and between {min_val} and {max_val}")


@dataclass
class GaussianCopulaConfig:
    num_rows: int | None = None
    random_seed: int | None = None
    exclude_identifiers: bool = True
    preserve_missingness: bool = True
    min_eigenvalue: float = 1e-6

    def __post_init__(self) -> None:
        if self.num_rows is not None:
            _require_int_in_range(self.num_rows, "num_rows", 1, MAX_SYNTHESIS_ROWS)
        _require_finite_float_in_range(
            self.min_eigenvalue, "min_eigenvalue", 1e-12, 1.0
        )


@dataclass
class CTGANConfig:
    num_rows: int | None = None
    epochs: int = 100
    batch_size: int = 100
    pac: int = 10
    random_seed: int | None = 42
    enable_gpu: bool = False
    exclude_identifiers: bool = True
    preserve_missingness: bool = True

    def __post_init__(self) -> None:
        if self.num_rows is not None:
            _require_int_in_range(self.num_rows, "num_rows", 1, MAX_SYNTHESIS_ROWS)
        _require_int_in_range(self.epochs, "epochs", 1, MAX_CTGAN_EPOCHS)
        _require_int_in_range(self.pac, "pac", 1, MAX_CTGAN_PAC)
        _require_int_in_range(self.batch_size, "batch_size", 2, MAX_BATCH_SIZE)
        if self.batch_size % 2 != 0:
            raise ValueError("batch_size must be a positive even integer")
        if self.batch_size % self.pac != 0:
            raise ValueError("batch_size must be divisible by pac")


@dataclass
class TVAEConfig:
    num_rows: int | None = None
    epochs: int = 100
    batch_size: int = 100
    loss_factor: int = 2
    random_seed: int | None = 42
    enable_gpu: bool = False
    exclude_identifiers: bool = True
    preserve_missingness: bool = True

    def __post_init__(self) -> None:
        if self.num_rows is not None:
            _require_int_in_range(self.num_rows, "num_rows", 1, MAX_SYNTHESIS_ROWS)
        _require_int_in_range(self.epochs, "epochs", 1, MAX_CTGAN_EPOCHS)
        _require_int_in_range(self.batch_size, "batch_size", 1, MAX_BATCH_SIZE)
        _require_int_in_range(self.loss_factor, "loss_factor", 1, MAX_TVAE_LOSS_FACTOR)


@dataclass
class SynthesisRequest:
    algorithm: str
    num_rows: int
    random_seed: int | None = None
    parameters: dict[str, Any] = field(default_factory=dict)
    output_format: str = "parquet"

    def __post_init__(self) -> None:
        if not self.algorithm or not self.algorithm.strip():
            raise ValueError("algorithm is required")
        self.algorithm = self.algorithm.strip().lower()
        if self.num_rows <= 0 or self.num_rows > MAX_SYNTHESIS_ROWS:
            raise ValueError(
                f"num_rows must be between 1 and {MAX_SYNTHESIS_ROWS}"
            )
        self.output_format = self.output_format.lower()
        if self.output_format not in {"parquet", "csv"}:
            raise ValueError(f"Unsupported output_format: {self.output_format}")


@dataclass
class SynthesisResult:
    synthetic_df: pd.DataFrame
    metadata: dict[str, Any] = field(default_factory=dict)
