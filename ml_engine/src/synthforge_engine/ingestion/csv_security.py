from pathlib import Path
from typing import Any

import pandas as pd

_FORMULA_PREFIXES = ("=", "+", "-", "@")
_CONTROL_PREFIXES = ("\t", "\r")


def _sanitize_csv_cell(value: Any) -> Any:
    """Neutralize spreadsheet formula triggers in string values without double-prefixing."""
    if not isinstance(value, str) or value == "":
        return value

    # Avoid double-prefixing values already neutralized with a leading apostrophe.
    if value.startswith("'"):
        return value

    stripped_spaces = value.lstrip(" ")
    if stripped_spaces.startswith(_CONTROL_PREFIXES) or value.lstrip().startswith(
        _FORMULA_PREFIXES
    ):
        return f"'{value}"

    return value


def sanitize_dataframe_for_csv(df: pd.DataFrame) -> pd.DataFrame:
    """Return a copy of df with string/object/categorical cells neutralized for CSV export."""
    sanitized = df.copy(deep=True)
    for col in sanitized.columns:
        series = sanitized[col]
        dtype = series.dtype

        if (
            pd.api.types.is_bool_dtype(dtype)
            or pd.api.types.is_numeric_dtype(dtype)
            or pd.api.types.is_datetime64_any_dtype(dtype)
        ):
            continue

        if isinstance(dtype, pd.CategoricalDtype):
            cat_dtype = dtype.categories.dtype
            if not (
                pd.api.types.is_string_dtype(cat_dtype)
                or pd.api.types.is_object_dtype(cat_dtype)
            ):
                continue
            new_cats = [_sanitize_csv_cell(c) for c in dtype.categories]
            if len(set(new_cats)) == len(new_cats):
                sanitized[col] = series.cat.rename_categories(new_cats)
            else:
                sanitized[col] = series.astype("object").map(_sanitize_csv_cell)
        elif pd.api.types.is_string_dtype(dtype) or pd.api.types.is_object_dtype(
            dtype
        ):
            sanitized[col] = series.map(_sanitize_csv_cell)

    return sanitized


def write_safe_csv(
    df: pd.DataFrame,
    dest: str | Path,
    **to_csv_kwargs: Any,
) -> None:
    """Write a DataFrame to CSV after neutralizing spreadsheet formula injection."""
    kwargs = {"index": False, **to_csv_kwargs}
    safe_df = sanitize_dataframe_for_csv(df)
    safe_df.to_csv(dest, **kwargs)
