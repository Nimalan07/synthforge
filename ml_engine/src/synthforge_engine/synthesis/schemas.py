from dataclasses import dataclass, field
from typing import Any

import pandas as pd


@dataclass
class GaussianCopulaConfig:
    num_rows: int | None = None
    random_seed: int | None = None
    exclude_identifiers: bool = True
    preserve_missingness: bool = True
    min_eigenvalue: float = 1e-6

    def __post_init__(self) -> None:
        if self.num_rows is not None and self.num_rows <= 0:
            raise ValueError("num_rows must be a positive integer")
        if self.min_eigenvalue <= 0:
            raise ValueError("min_eigenvalue must be positive")


@dataclass
class SynthesisResult:
    synthetic_df: pd.DataFrame
    metadata: dict[str, Any] = field(default_factory=dict)
