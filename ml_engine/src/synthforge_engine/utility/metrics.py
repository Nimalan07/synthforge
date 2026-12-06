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
    class_labels: list[str] | None = None,
) -> dict[str, Any]:
    """Compute standard classification metrics including macro and per-class F1."""
    roc_auc: float | None = None
    unique_true = np.unique(y_true)
    if y_proba is not None and len(unique_true) >= 2:
        try:
            if len(unique_true) == 2 and y_proba.shape[1] == 2 and np.max(unique_true) < 2:
                roc_auc = round(float(roc_auc_score(y_true, y_proba[:, 1])), 6)
            elif classes is not None and len(classes) == len(unique_true) and set(unique_true).issubset(set(classes)):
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

    all_label_ids = (
        list(range(len(class_labels)))
        if class_labels is not None
        else sorted({int(x) for x in np.unique(np.concatenate([y_true, y_pred]))})
    )
    per_class_scores = f1_score(
        y_true,
        y_pred,
        labels=all_label_ids,
        average=None,
        zero_division=0,
    )
    per_class_f1 = {
        (class_labels[idx] if class_labels is not None and idx < len(class_labels) else str(idx)): round(float(score), 6)
        for idx, score in zip(all_label_ids, per_class_scores)
    }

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
        "macro_f1": round(
            float(f1_score(y_true, y_pred, labels=all_label_ids, average="macro", zero_division=0)),
            6,
        ),
        "per_class_f1": per_class_f1,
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
