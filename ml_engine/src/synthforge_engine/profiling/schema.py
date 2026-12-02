import re
import warnings
from typing import Any

import pandas as pd

ID_NAME_PATTERN = re.compile(r"(^id$|_id$|^uuid$|^guid$|_uuid$)", re.IGNORECASE)
BINARY_STRINGS = {"0", "1", "true", "false", "yes", "no", "t", "f", "y", "n"}


def _is_mixed_type(series: pd.Series) -> bool:
    non_null = series.dropna()
    if len(non_null) == 0:
        return False
    as_str = non_null.astype(str).str.strip()
    numeric_mask = pd.to_numeric(as_str, errors="coerce").notna()
    numeric_ratio = float(numeric_mask.mean())
    return 0.1 < numeric_ratio < 0.9


def _looks_like_datetime(series: pd.Series) -> bool:
    non_null = series.dropna()
    if len(non_null) == 0:
        return False
    sample = non_null.head(200).astype(str).str.strip()
    # Avoid classifying pure numbers as datetimes
    if pd.to_numeric(sample, errors="coerce").notna().mean() > 0.5:
        return False
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        parsed = pd.to_datetime(sample, errors="coerce", format="mixed")
    return float(parsed.notna().mean()) >= 0.8


def detect_schema(df: pd.DataFrame) -> dict[str, dict[str, Any]]:
    """Detect semantic column types and nullability for a DataFrame."""
    schema: dict[str, dict[str, Any]] = {}

    for col in df.columns:
        series = df[col]
        non_null = series.dropna()
        col_name = str(col)
        nullable = bool(series.isna().any())
        mixed = False

        if len(non_null) == 0:
            inferred = "empty"
        elif pd.api.types.is_bool_dtype(series):
            inferred = "boolean"
        elif pd.api.types.is_datetime64_any_dtype(series):
            inferred = "datetime"
        elif pd.api.types.is_numeric_dtype(series):
            unique_vals = set(non_null.unique().tolist())
            uniqueness = len(unique_vals) / len(non_null)
            is_integer_like = pd.api.types.is_integer_dtype(series) or bool(
                (non_null % 1 == 0).all()
            )
            if is_integer_like and ID_NAME_PATTERN.search(col_name) and uniqueness >= 0.9:
                inferred = "identifier"
            elif is_integer_like and len(unique_vals) <= 2 and unique_vals.issubset({0, 1}):
                inferred = "binary"
            else:
                inferred = "numerical"
        else:
            mixed = _is_mixed_type(series)
            lowered = set(non_null.astype(str).str.strip().str.lower().unique().tolist())
            uniqueness = len(lowered) / len(non_null)
            if len(lowered) <= 2 and lowered.issubset(BINARY_STRINGS):
                inferred = "binary"
            elif _looks_like_datetime(series):
                inferred = "datetime"
            elif ID_NAME_PATTERN.search(col_name) and uniqueness >= 0.95:
                inferred = "identifier"
            elif uniqueness > 0.9 and float(non_null.astype(str).str.len().mean()) > 20:
                inferred = "text"
            else:
                inferred = "categorical"

        schema[col_name] = {
            "dtype": str(series.dtype),
            "inferred_type": inferred,
            "nullable": nullable,
            "is_mixed_type": mixed,
        }

    return schema
