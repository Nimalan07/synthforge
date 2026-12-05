from typing import Any

import numpy as np
import pandas as pd

from synthforge_engine.profiling.schema import detect_schema

EXCLUDED_TYPES = {"text", "datetime", "empty"}
DEFAULT_PUBLIC_BOUNDS = (0.0, 100000.0)


class DPTabularPreprocessor:
    """Privacy-aware tabular encoder using public bounds and fixed vocabularies (never private min/max/mean)."""

    def __init__(
        self,
        numerical_bounds: dict[str, tuple[float, float]] | None = None,
        categorical_vocabularies: dict[str, list[str]] | None = None,
        exclude_identifiers: bool = True,
    ) -> None:
        self.numerical_bounds = numerical_bounds or {}
        self.categorical_vocabularies = categorical_vocabularies or {}
        self.exclude_identifiers = exclude_identifiers

        self.columns: list[str] = []
        self.excluded_columns: dict[str, str] = {}
        self.col_specs: dict[str, dict[str, Any]] = {}
        self.total_dim: int = 0
        self.used_default_bounds: list[str] = []

    def fit_transform(self, df: pd.DataFrame) -> np.ndarray:
        schema = detect_schema(df)
        self.columns = []
        self.excluded_columns = {}
        self.col_specs = {}
        self.used_default_bounds = []
        encoded_parts: list[np.ndarray] = []

        for col in df.columns:
            col_name = str(col)
            inferred = schema[col_name]["inferred_type"]
            if self.exclude_identifiers and inferred == "identifier":
                self.excluded_columns[col_name] = "identifier"
                continue
            if inferred in EXCLUDED_TYPES:
                self.excluded_columns[col_name] = inferred
                continue

            self.columns.append(col_name)
            if col_name in self.categorical_vocabularies or (
                inferred in {"categorical", "boolean"}
                and col_name not in self.numerical_bounds
            ):
                if col_name in self.categorical_vocabularies:
                    vocab = list(dict.fromkeys(str(v) for v in self.categorical_vocabularies[col_name]))
                elif inferred == "boolean":
                    vocab = ["False", "True"]
                else:
                    raise ValueError(
                        f"Categorical column '{col_name}' requires a fixed public vocabulary in categorical_vocabularies to avoid private vocabulary leakage"
                    )
                vocab_with_other = vocab + ["__OTHER__"]
                idx_map = {val: i for i, val in enumerate(vocab_with_other)}
                arr = np.zeros((len(df), len(vocab_with_other)), dtype=np.float32)
                for row_i, val in enumerate(df[col].astype(str).tolist()):
                    idx = idx_map.get(val, idx_map["__OTHER__"])
                    arr[row_i, idx] = 1.0
                self.col_specs[col_name] = {
                    "kind": "categorical",
                    "vocab": vocab_with_other,
                    "is_bool": inferred == "boolean",
                    "dim": len(vocab_with_other),
                }
                encoded_parts.append(arr)
            else:
                if col_name in self.numerical_bounds:
                    low, high = self.numerical_bounds[col_name]
                    if low >= high:
                        raise ValueError(
                            f"Invalid numerical_bounds for '{col_name}': lower bound ({low}) must be strictly less than upper bound ({high})"
                        )
                else:
                    low, high = DEFAULT_PUBLIC_BOUNDS
                    self.used_default_bounds.append(col_name)

                vals = pd.to_numeric(df[col], errors="coerce").fillna(low).to_numpy(dtype=np.float32)
                clipped = np.clip(vals, low, high)
                scaled = (clipped - low) / (high - low)
                is_int = pd.api.types.is_integer_dtype(df[col])
                self.col_specs[col_name] = {
                    "kind": "numerical",
                    "low": float(low),
                    "high": float(high),
                    "is_int": bool(is_int),
                    "dim": 1,
                }
                encoded_parts.append(scaled.reshape(-1, 1))

        if not self.columns:
            raise ValueError("No usable columns found for DP synthesis")

        matrix = np.hstack(encoded_parts).astype(np.float32)
        self.total_dim = int(matrix.shape[1])
        return matrix

    def inverse_transform(self, matrix: np.ndarray) -> pd.DataFrame:
        data: dict[str, pd.Series] = {}
        offset = 0
        for col_name in self.columns:
            spec = self.col_specs[col_name]
            dim = spec["dim"]
            slice_arr = matrix[:, offset : offset + dim]
            offset += dim

            if spec["kind"] == "numerical":
                low, high = spec["low"], spec["high"]
                clipped = np.clip(slice_arr[:, 0], 0.0, 1.0)
                vals = low + clipped * (high - low)
                if spec["is_int"]:
                    data[col_name] = pd.Series(np.rint(vals).astype(np.int64))
                else:
                    data[col_name] = pd.Series(vals.astype(np.float64))
            else:
                vocab = spec["vocab"]
                indices = np.argmax(slice_arr, axis=1)
                decoded = [
                    vocab[int(i)] if vocab[int(i)] != "__OTHER__" else vocab[0]
                    for i in indices
                ]
                if spec["is_bool"]:
                    data[col_name] = pd.Series([v == "True" for v in decoded])
                else:
                    data[col_name] = pd.Series(decoded)

        return pd.DataFrame(data, columns=self.columns)
