from typing import Any

import pandas as pd
from sklearn.preprocessing import MinMaxScaler, RobustScaler, StandardScaler

from synthforge_engine.preprocessing.schemas import ScalingConfig

SCALERS = {
    "standard": StandardScaler,
    "minmax": MinMaxScaler,
    "robust": RobustScaler,
}


def _select_numeric_columns(df: pd.DataFrame, columns: list[str] | None) -> list[str]:
    if columns is not None:
        return [c for c in columns if c in df.columns and pd.api.types.is_numeric_dtype(df[c])]
    return [
        str(col)
        for col in df.columns
        if pd.api.types.is_numeric_dtype(df[col]) and not pd.api.types.is_bool_dtype(df[col])
    ]


def fit_transform_scaling(
    df: pd.DataFrame,
    config: ScalingConfig,
) -> tuple[pd.DataFrame, dict[str, Any], dict[str, Any]]:
    """Fit and apply numerical scaling (standard, minmax, or robust)."""
    out = df.copy()
    strategy = config.strategy.lower()
    if strategy == "none":
        return out, {"strategy": "none"}, {"strategy": "none", "scaled_columns": []}

    if strategy not in SCALERS:
        raise ValueError(f"Unsupported scaling strategy: {config.strategy}")

    target_cols = _select_numeric_columns(out, config.columns)
    if not target_cols or len(out) == 0:
        return out, {"strategy": strategy, "columns": []}, {
            "strategy": strategy,
            "scaled_columns": [],
        }

    scaler = SCALERS[strategy]()
    out[target_cols] = scaler.fit_transform(out[target_cols].astype(float))
    state = {"strategy": strategy, "columns": target_cols, "scaler": scaler}
    return out, state, {"strategy": strategy, "scaled_columns": target_cols}


def transform_scaling(df: pd.DataFrame, state: dict[str, Any]) -> pd.DataFrame:
    """Apply previously fitted numerical scaler to new data."""
    out = df.copy()
    strategy = state.get("strategy", "none")
    target_cols = [c for c in state.get("columns", []) if c in out.columns]
    if strategy == "none" or not target_cols or len(out) == 0:
        return out

    scaler = state["scaler"]
    out[target_cols] = scaler.transform(out[target_cols].astype(float))
    return out
