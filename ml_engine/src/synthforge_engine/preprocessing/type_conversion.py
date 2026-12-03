import warnings
from typing import Any

import pandas as pd

from synthforge_engine.preprocessing.schemas import TypeConversionConfig


def apply_type_conversions(
    df: pd.DataFrame,
    config: TypeConversionConfig,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Safely convert numeric-string and datetime columns without dropping identifiers."""
    out = df.copy()
    converted_numeric: list[str] = []
    converted_datetime: list[str] = []

    for col in config.numeric_columns:
        if col in out.columns:
            out[col] = pd.to_numeric(out[col], errors="coerce")
            converted_numeric.append(col)

    if config.auto_convert_numeric_strings:
        for col in out.columns:
            if col in converted_numeric or col in config.datetime_columns:
                continue
            if pd.api.types.is_object_dtype(out[col]) or pd.api.types.is_string_dtype(out[col]):
                non_null = out[col].dropna()
                if len(non_null) == 0:
                    continue
                parsed = pd.to_numeric(non_null.astype(str).str.strip(), errors="coerce")
                if float(parsed.notna().mean()) >= 0.9:
                    out[col] = pd.to_numeric(out[col].astype(str).str.strip(), errors="coerce")
                    converted_numeric.append(str(col))

    for col in config.datetime_columns:
        if col in out.columns:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", UserWarning)
                out[col] = pd.to_datetime(out[col], errors="coerce", format="mixed")
            converted_datetime.append(col)

    return out, {
        "converted_numeric": converted_numeric,
        "converted_datetime": converted_datetime,
    }
