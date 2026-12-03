import uuid
from typing import Any

import numpy as np
import pandas as pd
from ctgan import CTGAN

from synthforge_engine.profiling.schema import detect_schema
from synthforge_engine.synthesis.base import BaseSynthesizer
from synthforge_engine.synthesis.schemas import CTGANConfig, SynthesisResult

EXCLUDED_SEMANTIC_TYPES = {"text", "datetime", "empty"}


class CTGANSynthesizer(BaseSynthesizer):
    """Adapter for the standalone CTGAN generator behind SYNTHFORGE's BaseSynthesizer."""

    def __init__(self, config: CTGANConfig | None = None) -> None:
        self.config = config or CTGANConfig()
        self.model: CTGAN | None = None
        self.synthesized_columns: list[str] = []
        self.excluded_columns: dict[str, str] = {}
        self.constant_columns: dict[str, tuple[Any, float]] = {}
        self.discrete_columns: list[str] = []
        self.integer_columns: set[str] = set()
        self.boolean_columns: set[str] = set()
        self.missing_indicators: dict[str, str] = {}
        self.missing_tokens: dict[str, str] = {}
        self.train_row_count: int = 0
        self.is_fitted: bool = False

    def _make_unique_token(self, series: pd.Series, prefix: str) -> str:
        existing = set(series.dropna().astype(str).unique().tolist())
        while True:
            token = f"{prefix}_{uuid.uuid4().hex[:8]}"
            if token not in existing:
                return token

    def fit(self, df: pd.DataFrame) -> "CTGANSynthesizer":
        if df.empty or len(df.columns) == 0:
            raise ValueError("Cannot fit CTGANSynthesizer on an empty dataset")
        if len(df) < 2:
            raise ValueError("CTGANSynthesizer requires at least 2 training rows")

        self.train_row_count = int(len(df))
        schema = detect_schema(df)

        self.synthesized_columns = []
        self.excluded_columns = {}
        self.constant_columns = {}
        self.discrete_columns = []
        self.integer_columns = set()
        self.boolean_columns = set()
        self.missing_indicators = {}
        self.missing_tokens = {}

        prepared_data: dict[str, pd.Series] = {}

        for idx, col in enumerate(df.columns):
            col_name = str(col)
            series = df[col]
            inferred = schema[col_name]["inferred_type"]

            if self.config.exclude_identifiers and inferred == "identifier":
                self.excluded_columns[col_name] = "identifier"
                continue
            if inferred in EXCLUDED_SEMANTIC_TYPES:
                self.excluded_columns[col_name] = inferred
                continue

            self.synthesized_columns.append(col_name)
            non_null = series.dropna()
            missing_rate = float(series.isna().mean())

            # Constant column: store value & missing rate, skip GAN training on it
            if non_null.nunique() <= 1:
                const_val = non_null.iloc[0] if len(non_null) > 0 else None
                self.constant_columns[col_name] = (const_val, missing_rate)
                continue

            has_missing = bool(series.isna().any())
            if has_missing and self.config.preserve_missingness:
                ind_col = f"__sf_miss_{idx}_{uuid.uuid4().hex[:6]}__"
                self.missing_indicators[col_name] = ind_col
                prepared_data[ind_col] = series.isna().astype(int)
                self.discrete_columns.append(ind_col)

            if inferred == "numerical" or (
                inferred == "binary" and pd.api.types.is_numeric_dtype(series)
            ):
                numeric = pd.to_numeric(series, errors="coerce")
                num_non_null = numeric.dropna()
                if pd.api.types.is_integer_dtype(series) or bool(
                    len(num_non_null) > 0
                    and np.all(np.mod(num_non_null.to_numpy(dtype=float), 1.0) == 0.0)
                ):
                    self.integer_columns.add(col_name)

                median_val = float(num_non_null.median())
                prepared_data[col_name] = numeric.fillna(median_val).astype(float)
            else:
                if inferred == "boolean" or pd.api.types.is_bool_dtype(series):
                    self.boolean_columns.add(col_name)
                token = self._make_unique_token(series, "__SF_MISSING__")
                self.missing_tokens[col_name] = token
                prepared_data[col_name] = series.astype(object).where(
                    series.notna(), token
                ).astype(str)
                self.discrete_columns.append(col_name)

        if not self.synthesized_columns:
            raise ValueError(
                "No synthesizable columns found after excluding identifiers, text, datetime, and empty columns"
            )

        if prepared_data:
            train_df = pd.DataFrame(prepared_data)
            self.model = CTGAN(
                epochs=self.config.epochs,
                batch_size=self.config.batch_size,
                pac=self.config.pac,
                enable_gpu=self.config.enable_gpu,
                verbose=False,
            )
            if self.config.random_seed is not None:
                self.model.set_random_state(self.config.random_seed)
            self.model.fit(train_df, discrete_columns=self.discrete_columns)
        else:
            self.model = None

        self.is_fitted = True
        return self

    def sample(self, num_rows: int) -> pd.DataFrame:
        if not self.is_fitted:
            raise RuntimeError("CTGANSynthesizer must be fitted before calling sample()")
        if num_rows <= 0:
            raise ValueError("num_rows must be a positive integer")

        raw_syn = (
            self.model.sample(num_rows)
            if self.model is not None
            else pd.DataFrame(index=range(num_rows))
        )

        rng = np.random.default_rng(self.config.random_seed)
        output: dict[str, pd.Series] = {}

        for col_name in self.synthesized_columns:
            if col_name in self.constant_columns:
                const_val, missing_rate = self.constant_columns[col_name]
                series = pd.Series([const_val] * num_rows)
                if self.config.preserve_missingness and missing_rate > 0.0:
                    mask = rng.random(num_rows) < missing_rate
                    series = series.astype(object)
                    series[mask] = None
                output[col_name] = series
                continue

            col_series = raw_syn[col_name].copy()
            ind_col = self.missing_indicators.get(col_name)
            miss_mask = (
                raw_syn[ind_col].astype(int) == 1
                if ind_col and ind_col in raw_syn.columns
                else pd.Series([False] * num_rows)
            )

            if col_name in self.missing_tokens:
                token = self.missing_tokens[col_name]
                miss_mask = miss_mask | (col_series.astype(str) == token)

            if col_name in self.integer_columns:
                rounded = np.rint(pd.to_numeric(col_series, errors="coerce"))
                if miss_mask.any():
                    s = pd.Series(rounded, dtype="float64")
                    s[miss_mask.to_numpy()] = np.nan
                    output[col_name] = s.astype("Int64")
                else:
                    output[col_name] = pd.Series(rounded.astype(np.int64))
            elif col_name in self.boolean_columns:
                mapped = col_series.astype(str).str.lower().map(
                    {"true": True, "1": True, "false": False, "0": False}
                )
                if miss_mask.any():
                    mapped = mapped.astype(object)
                    mapped[miss_mask.to_numpy()] = None
                output[col_name] = mapped
            else:
                if miss_mask.any():
                    col_series = col_series.astype(object)
                    col_series[miss_mask.to_numpy()] = None
                output[col_name] = col_series

        return pd.DataFrame(output, columns=self.synthesized_columns)

    def fit_sample(
        self,
        df: pd.DataFrame,
        num_rows: int | None = None,
    ) -> SynthesisResult:
        self.fit(df)
        target_rows = num_rows or self.config.num_rows or self.train_row_count
        synthetic_df = self.sample(target_rows)
        metadata: dict[str, Any] = {
            "generator": "ctgan",
            "rows_requested": target_rows,
            "rows_generated": int(len(synthetic_df)),
            "columns_synthesized": list(self.synthesized_columns),
            "excluded_columns": dict(self.excluded_columns),
            "discrete_columns": [
                c
                for c in self.discrete_columns
                if c not in set(self.missing_indicators.values())
            ],
            "epochs": self.config.epochs,
            "batch_size": self.config.batch_size,
            "pac": self.config.pac,
            "enable_gpu": self.config.enable_gpu,
            "random_seed": self.config.random_seed,
            "preserve_missingness": self.config.preserve_missingness,
            "privacy_notice": "CTGAN does not provide differential privacy.",
        }
        return SynthesisResult(synthetic_df=synthetic_df, metadata=metadata)
