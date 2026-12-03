from typing import Any

import pandas as pd

from synthforge_engine.preprocessing.schemas import MissingValueConfig


def handle_missing_values(
    df: pd.DataFrame,
    config: MissingValueConfig,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Handle missing values via column/row dropping or statistical/constant imputation."""
    out = df.copy()
    dropped_columns: list[str] = []
    imputed_columns: dict[str, dict[str, Any]] = {}
    rows_before = int(len(out))

    # 1. Drop columns exceeding missingness threshold
    if config.drop_column_threshold is not None and len(out) > 0:
        missing_ratios = out.isna().mean()
        cols_to_drop = [
            str(col)
            for col, ratio in missing_ratios.items()
            if float(ratio) > config.drop_column_threshold
        ]
        if cols_to_drop:
            out = out.drop(columns=cols_to_drop)
            dropped_columns = cols_to_drop

    # 2. Drop rows exceeding row-level threshold or when strategy == drop_rows
    if config.drop_row_threshold is not None and len(out.columns) > 0:
        row_missing_ratios = out.isna().mean(axis=1)
        out = out.loc[row_missing_ratios <= config.drop_row_threshold].copy()

    if config.strategy == "drop_rows":
        out = out.dropna().copy()

    rows_after_drop = int(len(out))
    rows_dropped = rows_before - rows_after_drop

    # 3. Impute remaining missing values per column
    for col in out.columns:
        col_name = str(col)
        missing_count = int(out[col].isna().sum())
        if missing_count == 0:
            continue

        col_strategy = config.column_strategies.get(col_name, config.strategy)
        if col_strategy in {"none", "drop_rows"}:
            continue

        if col_strategy == "mean":
            if pd.api.types.is_numeric_dtype(out[col]):
                fill_val = float(out[col].mean())
                out[col] = out[col].fillna(fill_val)
                imputed_columns[col_name] = {
                    "strategy": "mean",
                    "missing_filled": missing_count,
                }
        elif col_strategy == "median":
            if pd.api.types.is_numeric_dtype(out[col]):
                fill_val = float(out[col].median())
                out[col] = out[col].fillna(fill_val)
                imputed_columns[col_name] = {
                    "strategy": "median",
                    "missing_filled": missing_count,
                }
        elif col_strategy == "mode":
            modes = out[col].mode(dropna=True)
            if len(modes) > 0:
                out[col] = out[col].fillna(modes.iloc[0])
                imputed_columns[col_name] = {
                    "strategy": "mode",
                    "missing_filled": missing_count,
                }
        elif col_strategy == "constant":
            fill_val = config.fill_value if config.fill_value is not None else "missing"
            if pd.api.types.is_numeric_dtype(out[col]) and not isinstance(fill_val, (int, float)):
                fill_val = 0
            out[col] = out[col].fillna(fill_val)
            imputed_columns[col_name] = {
                "strategy": "constant",
                "missing_filled": missing_count,
            }
        else:
            raise ValueError(f"Unsupported missing-value strategy: {col_strategy}")

    return out, {
        "dropped_columns": dropped_columns,
        "rows_dropped": rows_dropped,
        "imputed_columns": imputed_columns,
        "remaining_missing_cells": int(out.isna().sum().sum()),
    }
