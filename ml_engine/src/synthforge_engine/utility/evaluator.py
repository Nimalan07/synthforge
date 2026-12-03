from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
from sklearn.linear_model import LogisticRegression, Ridge
from sklearn.preprocessing import LabelEncoder

from synthforge_engine.ingestion.loader import load_dataset
from synthforge_engine.utility.metrics import (
    evaluate_classification,
    evaluate_regression,
)
from synthforge_engine.utility.preprocessing import (
    fit_transform_features,
    split_real_dataset,
)
from synthforge_engine.utility.schemas import UtilityConfig


def _build_model(task_type: str, model_family: str, random_seed: int):
    if task_type == "classification":
        if model_family == "linear":
            return LogisticRegression(max_iter=1000, random_state=random_seed)
        return RandomForestClassifier(n_estimators=50, random_state=random_seed)
    if model_family == "linear":
        return Ridge(random_state=random_seed)
    return RandomForestRegressor(n_estimators=50, random_state=random_seed)


def _train_and_eval_classification(
    train_df: pd.DataFrame,
    test_df: pd.DataFrame,
    feature_columns: list[str],
    target_column: str,
    model_family: str,
    random_seed: int,
) -> dict[str, Any]:
    x_train, x_test = fit_transform_features(train_df, test_df, feature_columns)

    le = LabelEncoder()
    y_train_raw = train_df[target_column].astype(str)
    y_test_raw = test_df[target_column].astype(str)

    # Fit LabelEncoder on union of train+test labels so unseen test labels map safely
    le.fit(pd.concat([y_train_raw, y_test_raw], ignore_index=True))
    y_train = le.transform(y_train_raw)
    y_test = le.transform(y_test_raw)

    if len(np.unique(y_train)) < 2:
        raise ValueError("Training split must contain at least 2 target classes")

    model = _build_model("classification", model_family, random_seed)
    model.fit(x_train, y_train)
    y_pred = model.predict(x_test)
    y_proba = model.predict_proba(x_test) if hasattr(model, "predict_proba") else None

    return evaluate_classification(
        y_true=y_test,
        y_pred=y_pred,
        y_proba=y_proba,
        classes=getattr(model, "classes_", None),
    )


def _train_and_eval_regression(
    train_df: pd.DataFrame,
    test_df: pd.DataFrame,
    feature_columns: list[str],
    target_column: str,
    model_family: str,
    random_seed: int,
) -> dict[str, Any]:
    x_train, x_test = fit_transform_features(train_df, test_df, feature_columns)
    y_train = pd.to_numeric(train_df[target_column], errors="coerce").to_numpy(dtype=float)
    y_test = pd.to_numeric(test_df[target_column], errors="coerce").to_numpy(dtype=float)

    model = _build_model("regression", model_family, random_seed)
    model.fit(x_train, y_train)
    y_pred = model.predict(x_test)
    return evaluate_regression(y_true=y_test, y_pred=y_pred)


def evaluate_utility_dataframes(
    real_df: pd.DataFrame,
    synthetic_df: pd.DataFrame,
    config: UtilityConfig,
) -> dict[str, Any]:
    """Run TRTR and TSTR downstream ML utility evaluation on the same held-out real test set."""
    target = config.target_column
    if target not in real_df.columns:
        raise ValueError(f"Target column '{target}' not found in real dataset")
    if target not in synthetic_df.columns:
        raise ValueError(f"Target column '{target}' not found in synthetic dataset")

    syn_clean = synthetic_df.dropna(subset=[target]).reset_index(drop=True)
    if len(syn_clean) < 5:
        raise ValueError("Synthetic dataset must have at least 5 non-null target rows")

    real_train, real_test, resolved_task = split_real_dataset(
        real_df=real_df,
        target_column=target,
        task_type=config.task_type,
        test_size=config.test_size,
        random_seed=config.random_seed,
    )

    common_features = [
        str(c)
        for c in real_df.columns
        if str(c) != target
        and str(c) in syn_clean.columns
        and real_train[c].notna().any()
        and syn_clean[c].notna().any()
    ]
    if not common_features:
        raise ValueError("No common usable feature columns between real and synthetic datasets")

    if resolved_task == "classification":
        trtr = _train_and_eval_classification(
            real_train, real_test, common_features, target, config.model_family, config.random_seed
        )
        tstr = _train_and_eval_classification(
            syn_clean, real_test, common_features, target, config.model_family, config.random_seed
        )
        primary_metric = "f1"
        ratio = (
            float(tstr["f1"]) / float(trtr["f1"])
            if trtr["f1"] > 1e-6
            else float(tstr["f1"])
        )
        utility_score = round(max(0.0, min(1.0, ratio)) * 100.0, 2)
    else:
        trtr = _train_and_eval_regression(
            real_train, real_test, common_features, target, config.model_family, config.random_seed
        )
        tstr = _train_and_eval_regression(
            syn_clean, real_test, common_features, target, config.model_family, config.random_seed
        )
        primary_metric = "r2"
        if trtr["r2"] > 1e-6:
            ratio = float(tstr["r2"]) / float(trtr["r2"])
            utility_score = round(max(0.0, min(1.0, ratio)) * 100.0, 2)
        else:
            ratio = float(trtr["mae"]) / max(float(tstr["mae"]), 1e-6)
            utility_score = round(max(0.0, min(1.0, ratio)) * 100.0, 2)

    return {
        "target_column": target,
        "task_type": resolved_task,
        "model_family": config.model_family,
        "feature_columns": common_features,
        "real_train_rows": int(len(real_train)),
        "real_test_rows": int(len(real_test)),
        "synthetic_train_rows": int(len(syn_clean)),
        "trtr": trtr,
        "tstr": tstr,
        "primary_metric": primary_metric,
        "tstr_to_trtr_ratio": round(ratio, 4),
        "utility_score": utility_score,
        "privacy_notice": (
            "High downstream ML utility (TSTR) does not establish privacy protection."
        ),
    }


def evaluate_utility_files(
    real_path: str | Path,
    synthetic_path: str | Path,
    config: UtilityConfig,
    real_format: str | None = None,
    synthetic_format: str | None = None,
) -> dict[str, Any]:
    real_df = load_dataset(real_path, file_format=real_format)
    synthetic_df = load_dataset(synthetic_path, file_format=synthetic_format)
    return evaluate_utility_dataframes(real_df, synthetic_df, config)
