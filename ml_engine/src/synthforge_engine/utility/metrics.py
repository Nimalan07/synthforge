from typing import Any

import numpy as np
from sklearn.metrics import (
    accuracy_score,
    f1_score,
    mean_absolute_error,
    precision_score,
    r2_score,
    recall_score,
    roc_auc_score,
    root_mean_squared_error,
)


def evaluate_classification(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    y_proba: np.ndarray | None = None,
    classes: np.ndarray | None = None,
) -> dict[str, Any]:
    """Compute standard classification metrics."""
    roc_auc: float | None = None
    unique_true = np.unique(y_true)
    if y_proba is not None and len(unique_true) >= 2:
        try:
            if len(unique_true) == 2 and y_proba.shape[1] == 2:
                roc_auc = round(float(roc_auc_score(y_true, y_proba[:, 1])), 6)
            elif classes is not None and len(classes) == len(unique_true):
                roc_auc = round(
                    float(
                        roc_auc_score(
                            y_true,
                            y_proba,
                            multi_class="ovr",
                            labels=classes,
                        )
                    ),
                    6,
                )
        except Exception:
            roc_auc = None

    return {
        "accuracy": round(float(accuracy_score(y_true, y_pred)), 6),
        "precision": round(
            float(precision_score(y_true, y_pred, average="weighted", zero_division=0)),
            6,
        ),
        "recall": round(
            float(recall_score(y_true, y_pred, average="weighted", zero_division=0)),
            6,
        ),
        "f1": round(
            float(f1_score(y_true, y_pred, average="weighted", zero_division=0)),
            6,
        ),
        "roc_auc": roc_auc,
    }


def evaluate_regression(
    y_true: np.ndarray,
    y_pred: np.ndarray,
) -> dict[str, Any]:
    """Compute standard regression metrics."""
    return {
        "mae": round(float(mean_absolute_error(y_true, y_pred)), 6),
        "rmse": round(float(root_mean_squared_error(y_true, y_pred)), 6),
        "r2": round(float(r2_score(y_true, y_pred)), 6),
    }
