from typing import Any

import numpy as np
import pandas as pd
from sklearn.model_selection import train_test_split
from sklearn.neighbors import NearestNeighbors

from synthforge_engine.privacy.features import prepare_feature_matrices


def run_nearest_neighbor_disclosure(
    real_df: pd.DataFrame,
    synthetic_df: pd.DataFrame,
    feature_columns: list[str],
    distance_threshold: float = 0.1,
    holdout_ratio: float = 0.3,
    random_seed: int = 42,
) -> dict[str, Any]:
    """Measure Distance to Closest Record (DCR) and close-match indicators."""
    if len(real_df) < 4 or len(synthetic_df) < 1:
        return {
            "applicable": False,
            "reason": "Insufficient rows for nearest-neighbor disclosure check",
        }

    real_ref_a, real_ref_b = train_test_split(
        real_df,
        test_size=holdout_ratio,
        random_state=random_seed,
    )

    x_syn, x_real_all, x_ref_a, x_ref_b = prepare_feature_matrices(
        fit_df=real_ref_a,
        target_dfs=[synthetic_df, real_df, real_ref_a, real_ref_b],
        feature_columns=feature_columns,
    )

    nn_all = NearestNeighbors(n_neighbors=1, metric="euclidean").fit(x_real_all)
    dcr_all = nn_all.kneighbors(x_syn, return_distance=True)[0].ravel()

    nn_a = NearestNeighbors(n_neighbors=1, metric="euclidean").fit(x_ref_a)
    dcr_a = nn_a.kneighbors(x_syn, return_distance=True)[0].ravel()

    nn_b = NearestNeighbors(n_neighbors=1, metric="euclidean").fit(x_ref_b)
    dcr_b = nn_b.kneighbors(x_syn, return_distance=True)[0].ravel()

    exact_matches = int(np.sum(dcr_all <= 1e-8))
    close_matches = int(np.sum(dcr_all <= distance_threshold))
    total_syn = int(len(synthetic_df))

    med_a = float(np.median(dcr_a))
    med_b = float(np.median(dcr_b))
    dcr_ratio = med_a / med_b if med_b > 1e-9 else 1.0

    close_rate = close_matches / total_syn
    exact_rate = exact_matches / total_syn
    risk_level = (
        "high"
        if exact_rate > 0.05 or close_rate > 0.25
        else "moderate"
        if close_rate > 0.05
        else "low"
    )

    return {
        "applicable": True,
        "risk_indicator": risk_level,
        "distance_threshold": distance_threshold,
        "synthetic_row_count": total_syn,
        "exact_match_count": exact_matches,
        "exact_match_rate": round(exact_rate, 6),
        "close_match_count": close_matches,
        "close_match_rate": round(close_rate, 6),
        "min_dcr": round(float(np.min(dcr_all)), 6),
        "p05_dcr": round(float(np.percentile(dcr_all, 5)), 6),
        "median_dcr": round(float(np.median(dcr_all)), 6),
        "mean_dcr": round(float(np.mean(dcr_all)), 6),
        "dcr_split_ratio": round(dcr_ratio, 6),
        "note": "Nearest-neighbour similarity is a risk indicator, not proof of disclosure.",
    }
