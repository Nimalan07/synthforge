from typing import Any

import pandas as pd
from sklearn.preprocessing import OneHotEncoder

from synthforge_engine.preprocessing.schemas import EncodingConfig


def _select_categorical_columns(df: pd.DataFrame, columns: list[str] | None) -> list[str]:
    if columns is not None:
        return [c for c in columns if c in df.columns]
    return [
        str(col)
        for col in df.columns
        if pd.api.types.is_object_dtype(df[col])
        or pd.api.types.is_string_dtype(df[col])
        or isinstance(df[col].dtype, pd.CategoricalDtype)
    ]


def fit_transform_encoding(
    df: pd.DataFrame,
    config: EncodingConfig,
) -> tuple[pd.DataFrame, dict[str, Any], dict[str, Any]]:
    """Fit and apply categorical encoding (label or one-hot) with safe unseen handling."""
    out = df.copy()
    strategy = config.strategy.lower()
    if strategy == "none":
        return out, {"strategy": "none"}, {"strategy": "none", "encoded_columns": []}

    target_cols = _select_categorical_columns(out, config.columns)
    if not target_cols:
        return out, {"strategy": strategy, "columns": []}, {
            "strategy": strategy,
            "encoded_columns": [],
        }

    if strategy == "label":
        mappings: dict[str, dict[str, int]] = {}
        for col in target_cols:
            vals = sorted(out[col].fillna("__MISSING__").astype(str).unique().tolist())
            mapping = {val: idx for idx, val in enumerate(vals)}
            mappings[col] = mapping
            out[col] = out[col].fillna("__MISSING__").astype(str).map(mapping).fillna(-1).astype(int)

        state = {"strategy": "label", "columns": target_cols, "mappings": mappings}
        return out, state, {"strategy": "label", "encoded_columns": target_cols}

    if strategy == "onehot":
        encoder = OneHotEncoder(handle_unknown="ignore", sparse_output=False)
        prepared = out[target_cols].fillna("__MISSING__").astype(str)
        encoded_arr = encoder.fit_transform(prepared)
        feature_names = list(encoder.get_feature_names_out(target_cols))
        encoded_df = pd.DataFrame(encoded_arr, columns=feature_names, index=out.index)
        out = pd.concat([out.drop(columns=target_cols), encoded_df], axis=1)

        state = {"strategy": "onehot", "columns": target_cols, "encoder": encoder}
        return out, state, {
            "strategy": "onehot",
            "encoded_columns": target_cols,
            "generated_columns": feature_names,
        }

    raise ValueError(f"Unsupported encoding strategy: {config.strategy}")


def transform_encoding(df: pd.DataFrame, state: dict[str, Any]) -> pd.DataFrame:
    """Apply previously fitted categorical encoders to new data safely."""
    out = df.copy()
    strategy = state.get("strategy", "none")
    target_cols = [c for c in state.get("columns", []) if c in out.columns]
    if strategy == "none" or not target_cols:
        return out

    if strategy == "label":
        mappings = state["mappings"]
        for col in target_cols:
            mapping = mappings[col]
            out[col] = (
                out[col]
                .fillna("__MISSING__")
                .astype(str)
                .map(mapping)
                .fillna(-1)
                .astype(int)
            )
        return out

    if strategy == "onehot":
        encoder: OneHotEncoder = state["encoder"]
        prepared = out[target_cols].fillna("__MISSING__").astype(str)
        encoded_arr = encoder.transform(prepared)
        feature_names = list(encoder.get_feature_names_out(target_cols))
        encoded_df = pd.DataFrame(encoded_arr, columns=feature_names, index=out.index)
        return pd.concat([out.drop(columns=target_cols), encoded_df], axis=1)

    raise ValueError(f"Unsupported encoding strategy: {strategy}")
