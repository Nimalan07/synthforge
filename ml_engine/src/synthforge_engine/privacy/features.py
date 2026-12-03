import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler


def prepare_feature_matrices(
    fit_df: pd.DataFrame,
    target_dfs: list[pd.DataFrame],
    feature_columns: list[str],
) -> list[np.ndarray]:
    """Fit normalization/encoding ONLY on fit_df and transform target_dfs."""
    numeric_cols = [
        c for c in feature_columns if pd.api.types.is_numeric_dtype(fit_df[c])
    ]
    categorical_cols = [c for c in feature_columns if c not in numeric_cols]

    transformers = []
    if numeric_cols:
        transformers.append(
            (
                "num",
                Pipeline(
                    steps=[
                        ("imputer", SimpleImputer(strategy="median")),
                        ("scaler", StandardScaler()),
                    ]
                ),
                numeric_cols,
            )
        )
    if categorical_cols:
        transformers.append(
            (
                "cat",
                Pipeline(
                    steps=[
                        ("imputer", SimpleImputer(strategy="most_frequent")),
                        ("encoder", OneHotEncoder(handle_unknown="ignore", sparse_output=False)),
                    ]
                ),
                categorical_cols,
            )
        )

    if not transformers:
        raise ValueError("No usable common feature columns for privacy evaluation")

    ct = ColumnTransformer(transformers=transformers, remainder="drop")
    ct.fit(fit_df[feature_columns])
    return [np.asarray(ct.transform(df[feature_columns]), dtype=float) for df in target_dfs]
