from typing import Any

import numpy as np
import pandas as pd

from synthforge_engine.profiling.schema import detect_schema
from synthforge_engine.synthesis.base import BaseSynthesizer
from synthforge_engine.synthesis.marginal import (
    CategoricalMarginal,
    NumericalMarginal,
)
from synthforge_engine.synthesis.schemas import (
    GaussianCopulaConfig,
    SynthesisResult,
)
from synthforge_engine.synthesis.utils import stabilize_correlation_matrix

EXCLUDED_SEMANTIC_TYPES = {"text", "datetime", "empty"}


class GaussianCopulaSynthesizer(BaseSynthesizer):
    """Gaussian Copula tabular synthesizer supporting mixed numerical/categorical data."""

    def __init__(self, config: GaussianCopulaConfig | None = None) -> None:
        self.config = config or GaussianCopulaConfig()
        self.rng = np.random.default_rng(self.config.random_seed)
        self.marginals: dict[str, NumericalMarginal | CategoricalMarginal] = {}
        self.synthesized_columns: list[str] = []
        self.excluded_columns: dict[str, str] = {}
        self.correlation_matrix: np.ndarray | None = None
        self.train_row_count: int = 0
        self.is_fitted: bool = False

    def fit(self, df: pd.DataFrame) -> "GaussianCopulaSynthesizer":
        if df.empty or len(df.columns) == 0:
            raise ValueError("Cannot fit GaussianCopulaSynthesizer on an empty dataset")

        self.train_row_count = int(len(df))
        schema = detect_schema(df)

        self.marginals = {}
        self.synthesized_columns = []
        self.excluded_columns = {}

        for col in df.columns:
            col_name = str(col)
            inferred = schema[col_name]["inferred_type"]

            if self.config.exclude_identifiers and inferred == "identifier":
                self.excluded_columns[col_name] = "identifier"
                continue
            if inferred in EXCLUDED_SEMANTIC_TYPES:
                self.excluded_columns[col_name] = inferred
                continue

            if inferred == "numerical" or (
                inferred == "binary" and pd.api.types.is_numeric_dtype(df[col])
            ):
                marginal: NumericalMarginal | CategoricalMarginal = NumericalMarginal().fit(
                    df[col]
                )
            else:
                marginal = CategoricalMarginal().fit(df[col])

            self.marginals[col_name] = marginal
            self.synthesized_columns.append(col_name)

        if not self.synthesized_columns:
            raise ValueError(
                "No synthesizable columns found after excluding identifiers, text, datetime, and empty columns"
            )

        latent_cols = [
            self.marginals[col].to_gaussian(df[col], self.rng)
            for col in self.synthesized_columns
        ]
        z_matrix = np.column_stack(latent_cols)

        if len(self.synthesized_columns) == 1 or len(df) < 2:
            raw_corr = np.eye(len(self.synthesized_columns), dtype=float)
        else:
            raw_corr = np.corrcoef(z_matrix, rowvar=False)

        self.correlation_matrix = stabilize_correlation_matrix(
            raw_corr,
            min_eigenvalue=self.config.min_eigenvalue,
        )
        self.is_fitted = True
        return self

    def sample(self, num_rows: int) -> pd.DataFrame:
        if not self.is_fitted or self.correlation_matrix is None:
            raise RuntimeError("Synthesizer must be fitted before calling sample()")
        if num_rows <= 0:
            raise ValueError("num_rows must be a positive integer")

        d = len(self.synthesized_columns)
        latent_samples = self.rng.multivariate_normal(
            mean=np.zeros(d, dtype=float),
            cov=self.correlation_matrix,
            size=num_rows,
        )
        if latent_samples.ndim == 1:
            latent_samples = latent_samples.reshape(num_rows, 1)

        data: dict[str, pd.Series] = {}
        for idx, col in enumerate(self.synthesized_columns):
            data[col] = self.marginals[col].from_gaussian(
                latent_samples[:, idx],
                self.rng,
                preserve_missingness=self.config.preserve_missingness,
            )

        return pd.DataFrame(data, columns=self.synthesized_columns)

    def fit_sample(
        self,
        df: pd.DataFrame,
        num_rows: int | None = None,
    ) -> SynthesisResult:
        self.fit(df)
        target_rows = num_rows or self.config.num_rows or self.train_row_count
        synthetic_df = self.sample(target_rows)
        metadata: dict[str, Any] = {
            "generator": "gaussian_copula",
            "rows_requested": target_rows,
            "rows_generated": int(len(synthetic_df)),
            "columns_synthesized": list(self.synthesized_columns),
            "excluded_columns": dict(self.excluded_columns),
            "random_seed": self.config.random_seed,
            "preserve_missingness": self.config.preserve_missingness,
            "privacy_notice": (
                "Gaussian Copula is not differentially private; "
                "privacy evaluation is required before external release."
            ),
        }
        return SynthesisResult(synthetic_df=synthetic_df, metadata=metadata)
