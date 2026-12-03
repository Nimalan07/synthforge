from dataclasses import dataclass, field
from typing import Any

import pandas as pd

MAX_SYNTHESIS_ROWS = 1_000_000
MAX_CTGAN_EPOCHS = 2000


@dataclass
class GaussianCopulaConfig:
    num_rows: int | None = None
    random_seed: int | None = None
    exclude_identifiers: bool = True
    preserve_missingness: bool = True
    min_eigenvalue: float = 1e-6

    def __post_init__(self) -> None:
        if self.num_rows is not None and (
            self.num_rows <= 0 or self.num_rows > MAX_SYNTHESIS_ROWS
        ):
            raise ValueError(
                f"num_rows must be between 1 and {MAX_SYNTHESIS_ROWS}"
            )
        if self.min_eigenvalue <= 0:
            raise ValueError("min_eigenvalue must be positive")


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
        if self.num_rows is not None and (
            self.num_rows <= 0 or self.num_rows > MAX_SYNTHESIS_ROWS
        ):
            raise ValueError(
                f"num_rows must be between 1 and {MAX_SYNTHESIS_ROWS}"
            )
        if self.epochs <= 0 or self.epochs > MAX_CTGAN_EPOCHS:
            raise ValueError(
                f"epochs must be between 1 and {MAX_CTGAN_EPOCHS}"
            )
        if self.pac <= 0:
            raise ValueError("pac must be a positive integer")
        if self.batch_size <= 0 or self.batch_size % 2 != 0:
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
        if self.num_rows is not None and (
            self.num_rows <= 0 or self.num_rows > MAX_SYNTHESIS_ROWS
        ):
            raise ValueError(
                f"num_rows must be between 1 and {MAX_SYNTHESIS_ROWS}"
            )
        if self.epochs <= 0 or self.epochs > MAX_CTGAN_EPOCHS:
            raise ValueError(
                f"epochs must be between 1 and {MAX_CTGAN_EPOCHS}"
            )
        if self.batch_size <= 0:
            raise ValueError("batch_size must be a positive integer")
        if self.loss_factor <= 0:
            raise ValueError("loss_factor must be a positive integer")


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
