from typing import Any

import numpy as np
import pandas as pd
from sklearn.metrics import accuracy_score, f1_score, precision_score, recall_score, roc_auc_score
from sklearn.model_selection import train_test_split
from sklearn.neighbors import NearestNeighbors

from synthforge_engine.privacy.features import prepare_feature_matrices


def run_membership_inference_attack(
    real_df: pd.DataFrame,
    synthetic_df: pd.DataFrame,
    feature_columns: list[str],
    holdout_ratio: float = 0.3,
    calibration_ratio: float = 0.5,
    random_seed: int = 42,
) -> dict[str, Any]:
    """Distance-based Membership Inference Attack with disjoint calibration and evaluation splits."""
    if len(real_df) < 12 or len(synthetic_df) < 2:
        return {
            "applicable": False,
            "reason": "Requires at least 12 real rows and 2 synthetic rows for split MIA evaluation",
        }

    # Split real_df into simulated member pool and non-member holdout pool
    members_pool, nonmembers_pool = train_test_split(
        real_df,
        test_size=holdout_ratio,
        random_state=random_seed,
    )
    # Disjoint calibration vs evaluation splits (never calibrate and evaluate on same records)
    cal_mem, eval_mem = train_test_split(
        members_pool,
        test_size=1.0 - calibration_ratio,
        random_state=random_seed + 1,
    )
    cal_non, eval_non = train_test_split(
        nonmembers_pool,
        test_size=1.0 - calibration_ratio,
        random_state=random_seed + 2,
    )

    x_syn, x_cal_mem, x_cal_non, x_eval_mem, x_eval_non = prepare_feature_matrices(
        fit_df=cal_mem,
        target_dfs=[synthetic_df, cal_mem, cal_non, eval_mem, eval_non],
        feature_columns=feature_columns,
    )

    nn = NearestNeighbors(n_neighbors=1, metric="euclidean")
    nn.fit(x_syn)

    cal_mem_dist = nn.kneighbors(x_cal_mem, return_distance=True)[0].ravel()
    cal_non_dist = nn.kneighbors(x_cal_non, return_distance=True)[0].ravel()

    # Calibrate threshold on calibration set to maximize accuracy
    cal_dists = np.concatenate([cal_mem_dist, cal_non_dist])
    cal_labels = np.concatenate(
        [np.ones(len(cal_mem_dist), dtype=int), np.zeros(len(cal_non_dist), dtype=int)]
    )
    candidate_thresholds = np.quantile(cal_dists, np.linspace(0.1, 0.9, 17))
    best_thresh = float(np.median(cal_dists))
    best_cal_acc = -1.0
    for thresh in candidate_thresholds:
        preds = (cal_dists <= thresh).astype(int)
        acc = float(accuracy_score(cal_labels, preds))
        if acc > best_cal_acc:
            best_cal_acc = acc
            best_thresh = float(thresh)

    # Evaluate on held-out evaluation records
    eval_mem_dist = nn.kneighbors(x_eval_mem, return_distance=True)[0].ravel()
    eval_non_dist = nn.kneighbors(x_eval_non, return_distance=True)[0].ravel()
    eval_dists = np.concatenate([eval_mem_dist, eval_non_dist])
    eval_labels = np.concatenate(
        [np.ones(len(eval_mem_dist), dtype=int), np.zeros(len(eval_non_dist), dtype=int)]
    )
    eval_preds = (eval_dists <= best_thresh).astype(int)

    acc = float(accuracy_score(eval_labels, eval_preds))
    prec = float(precision_score(eval_labels, eval_preds, zero_division=0))
    rec = float(recall_score(eval_labels, eval_preds, zero_division=0))
    f1 = float(f1_score(eval_labels, eval_preds, zero_division=0))
    # Closer distance -> higher membership score (-dist)
    auc = float(roc_auc_score(eval_labels, -eval_dists))
    advantage = max(0.0, (acc - 0.5) * 2.0)

    risk_level = "high" if auc >= 0.70 or advantage >= 0.30 else "moderate" if auc >= 0.58 else "low"

    return {
        "applicable": True,
        "risk_indicator": risk_level,
        "attack_accuracy": round(acc, 6),
        "attack_precision": round(prec, 6),
        "attack_recall": round(rec, 6),
        "attack_f1": round(f1, 6),
        "roc_auc": round(auc, 6),
        "attack_advantage": round(advantage, 6),
        "calibrated_threshold": round(best_thresh, 6),
        "sample_sizes": {
            "calibration_members": int(len(cal_mem)),
            "calibration_nonmembers": int(len(cal_non)),
            "eval_members": int(len(eval_mem)),
            "eval_nonmembers": int(len(eval_non)),
        },
        "assumptions": (
            "Simulates member vs non-member pools via a random split of real_df; "
            "if all real_df rows were used to train the generator, this approximates "
            "relative proximity rather than true unseen non-members."
        ),
    }
