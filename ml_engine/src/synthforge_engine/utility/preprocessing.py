import math

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler


def infer_task_type(target_series: pd.Series) -> str:
    """Infer classification vs regression from a target Series."""
    non_null = target_series.dropna()
    if len(non_null) == 0:
        raise ValueError("Target column contains only missing values")

    if pd.api.types.is_bool_dtype(non_null) or pd.api.types.is_object_dtype(non_null) or pd.api.types.is_string_dtype(non_null):
        return "classification"

    unique_count = int(non_null.nunique())
    if pd.api.types.is_integer_dtype(non_null) and unique_count <= 15 and unique_count < len(non_null) * 0.5:
        return "classification"

    return "regression"


def split_real_dataset(
    real_df: pd.DataFrame,
    target_column: str,
    task_type: str,
    test_size: float,
    random_seed: int,
) -> tuple[pd.DataFrame, pd.DataFrame, str]:
    """Deterministically split real data into train and held-out test sets."""
    if target_column not in real_df.columns:
        raise ValueError(f"Target column '{target_column}' not found in real dataset")
    if not 0 < test_size < 1:
        raise ValueError("test_size must be between 0 and 1")
    if task_type not in ("auto", "classification", "regression"):
        raise ValueError("task_type must be auto, classification, or regression")

    clean = real_df.dropna(subset=[target_column]).reset_index(drop=True)
    if len(clean) < 10:
        raise ValueError("Real dataset must have at least 10 non-null target rows for utility evaluation")

    resolved_task = infer_task_type(clean[target_column]) if task_type == "auto" else task_type

    test_rows = math.ceil(len(clean) * test_size)
    train_rows = len(clean) - test_rows

    stratify_col = None
    if resolved_task == "classification":
        counts = clean[target_column].value_counts()
        if len(counts) < 2:
            raise ValueError("Classification target must contain at least 2 classes")
        if int(counts.min()) >= 2 and test_rows >= len(counts) and train_rows >= len(counts):
            stratify_col = clean[target_column]

    train_df, test_df = train_test_split(
        clean,
        test_size=test_size,
        random_state=random_seed,
        stratify=stratify_col,
    )
    return train_df.reset_index(drop=True), test_df.reset_index(drop=True), resolved_task


def fit_transform_features(
    train_df: pd.DataFrame,
    test_df: pd.DataFrame,
    feature_columns: list[str],
) -> tuple[np.ndarray, np.ndarray]:
    """Fit preprocessing ONLY on train_df and transform both train_df and test_df."""
    numeric_cols = [
        c for c in feature_columns if pd.api.types.is_numeric_dtype(train_df[c])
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
        raise ValueError("No usable feature columns available for utility evaluation")

    preprocessor = ColumnTransformer(transformers=transformers, remainder="drop")
    x_train = preprocessor.fit_transform(train_df[feature_columns])
    x_test = preprocessor.transform(test_df[feature_columns])
    return np.asarray(x_train, dtype=float), np.asarray(x_test, dtype=float)
