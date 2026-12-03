from typing import Any

import numpy as np
import pandas as pd


def evaluate_correlation(
    real_df: pd.DataFrame,
    synthetic_df: pd.DataFrame,
    numerical_columns: list[str],
) -> dict[str, Any]:
    """Compare pairwise Pearson correlation matrices across numerical columns."""
    if len(numerical_columns) < 2 or len(real_df) < 2 or len(synthetic_df) < 2:
        return {
            "applicable": False,
            "score": None,
            "compared_pairs": 0,
            "mean_absolute_difference": None,
            "reason": "Requires at least 2 numerical columns and 2 rows",
        }

    r_num = real_df[numerical_columns].apply(pd.to_numeric, errors="coerce")
    s_num = synthetic_df[numerical_columns].apply(pd.to_numeric, errors="coerce")

    r_corr = r_num.corr(method="pearson").to_numpy(dtype=float)
    s_corr = s_num.corr(method="pearson").to_numpy(dtype=float)

    diffs: list[float] = []
    pair_details: dict[str, dict[str, float]] = {}
    n = len(numerical_columns)

    for i in range(n):
        for j in range(i + 1, n):
            r_val = r_corr[i, j]
            s_val = s_corr[i, j]
            if np.isnan(r_val) or np.isnan(s_val):
                continue
            diff = abs(float(r_val) - float(s_val))
            diffs.append(diff)
            pair_details[f"{numerical_columns[i]}__{numerical_columns[j]}"] = {
                "real_correlation": round(float(r_val), 6),
                "synthetic_correlation": round(float(s_val), 6),
                "abs_difference": round(diff, 6),
            }

    if not diffs:
        return {
            "applicable": False,
            "score": None,
            "compared_pairs": 0,
            "mean_absolute_difference": None,
            "reason": "No valid non-constant numerical pairs to correlate",
        }

    mean_abs_diff = float(np.mean(diffs))
    similarity = max(0.0, min(1.0, 1.0 - (mean_abs_diff / 2.0)))

    return {
        "applicable": True,
        "score": round(similarity, 6),
        "compared_pairs": len(diffs),
        "mean_absolute_difference": round(mean_abs_diff, 6),
        "pairs": pair_details,
    }
