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
    allow_unseen_test_labels: bool = False,
) -> tuple[dict[str, Any], list[str]]:
    x_train, x_test = fit_transform_features(train_df, test_df, feature_columns)

    le = LabelEncoder()
    y_train_raw = train_df[target_column].astype(str)
    y_test_raw = test_df[target_column].astype(str)

    # Fit LabelEncoder ONLY on training labels to avoid test-label leakage
    le.fit(y_train_raw)
    train_classes = list(le.classes_)
    unseen_labels = sorted(set(y_test_raw) - set(train_classes))
    if unseen_labels and not allow_unseen_test_labels:
        raise ValueError(
            f"Test set contains classes absent from training data: {unseen_labels}"
        )

    y_train = le.transform(y_train_raw)
    if len(np.unique(y_train)) < 2 and not allow_unseen_test_labels:
        raise ValueError("Training split must contain at least 2 target classes")

    all_labels = train_classes + unseen_labels
    label_to_idx = {label: idx for idx, label in enumerate(all_labels)}
    y_test = np.array([label_to_idx[val] for val in y_test_raw], dtype=int)

    model = _build_model("classification", model_family, random_seed)
    model.fit(x_train, y_train)
    y_pred = model.predict(x_test)
    y_proba = model.predict_proba(x_test) if hasattr(model, "predict_proba") else None

    metrics = evaluate_classification(
        y_true=y_test,
        y_pred=y_pred,
        y_proba=y_proba,
        classes=getattr(model, "classes_", None),
        class_labels=all_labels,
    )
    return metrics, unseen_labels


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

    missing_synthetic_classes: list[str] = []
    if resolved_task == "classification":
        trtr, _ = _train_and_eval_classification(
            real_train,
            real_test,
            common_features,
            target,
            config.model_family,
            config.random_seed,
            allow_unseen_test_labels=False,
        )
        tstr, missing_synthetic_classes = _train_and_eval_classification(
            syn_clean,
            real_test,
            common_features,
            target,
            config.model_family,
            config.random_seed,
            allow_unseen_test_labels=True,
        )
        primary_metric = "macro_f1"
        trtr_score = float(trtr["macro_f1"])
        tstr_score = float(tstr["macro_f1"])
        ratio = tstr_score / trtr_score if trtr_score > 1e-6 else tstr_score
        utility_score = round(max(0.0, min(1.0, ratio)) * 100.0, 2)
    else:
        trtr = _train_and_eval_regression(
            real_train, real_test, common_features, target, config.model_family, config.random_seed
        )
        tstr = _train_and_eval_regression(
            syn_clean, real_test, common_features, target, config.model_family, config.random_seed
        )
        primary_metric = "mae"
        trtr_mae = float(trtr["mae"])
        tstr_mae = float(tstr["mae"])
        if not np.isfinite(trtr_mae) or not np.isfinite(tstr_mae):
            raise ValueError("Regression MAE must be finite")
        if trtr_mae <= 1e-12:
            ratio = 1.0 if tstr_mae <= 1e-12 else 0.0
        else:
            ratio = trtr_mae / max(tstr_mae, 1e-12)
        utility_score = round(max(0.0, min(1.0, ratio)) * 100.0, 2)

    test_row_count = int(len(real_test))
    if test_row_count < 10:
        evaluation_confidence = "insufficient"
        reliability_warning = (
            f"Held-out real test set has only {test_row_count} rows (< 10); "
            "results are inconclusive and not statistically reliable."
        )
    elif test_row_count < 30:
        evaluation_confidence = "very_limited_exploratory"
        reliability_warning = (
            f"Held-out real test set has {test_row_count} rows (< 30); "
            "treat results as exploratory only."
        )
    elif test_row_count < 100:
        evaluation_confidence = "exploratory"
        reliability_warning = None
    elif test_row_count < 500:
        evaluation_confidence = "informative"
        reliability_warning = None
    else:
        evaluation_confidence = "strong"
        reliability_warning = None

    if missing_synthetic_classes:
        missing_msg = (
            "Synthetic training data is missing real test classes: "
            f"{missing_synthetic_classes}."
        )
        reliability_warning = (
            f"{reliability_warning} {missing_msg}" if reliability_warning else missing_msg
        )

    real_test_class_distribution = None
    class_balance_summary = None
    if resolved_task == "classification":
        full_counts = real_df[target].dropna().astype(str).value_counts()
        test_counts = real_test[target].astype(str).value_counts()
        train_counts = real_train[target].astype(str).value_counts()
        real_test_class_distribution = {str(k): int(v) for k, v in test_counts.items()}
        class_balance_summary = {
            "num_classes": int(len(full_counts)),
            "min_class_count": int(full_counts.min()),
            "max_class_proportion": round(float(full_counts.max() / full_counts.sum()), 4),
            "all_classes_in_test": set(full_counts.index).issubset(set(test_counts.index)),
            "all_test_classes_in_train": set(test_counts.index).issubset(set(train_counts.index)),
            "missing_synthetic_classes": missing_synthetic_classes,
        }

    return {
        "target_column": target,
        "task_type": resolved_task,
        "model_family": config.model_family,
        "feature_columns": common_features,
        "real_train_rows": int(len(real_train)),
        "real_test_rows": test_row_count,
        "synthetic_train_rows": int(len(syn_clean)),
        "real_test_class_distribution": real_test_class_distribution,
        "class_balance_summary": class_balance_summary,
        "evaluation_confidence": evaluation_confidence,
        "reliability_warning": reliability_warning,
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
