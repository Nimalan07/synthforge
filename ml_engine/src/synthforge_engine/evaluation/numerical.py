from typing import Any

import numpy as np
import pandas as pd
from scipy.stats import ks_2samp, wasserstein_distance


def _scale_factor(series: pd.Series) -> float:
    q75, q25 = np.percentile(series, [75, 25])
    iqr = float(q75 - q25)
    if iqr > 1e-9:
        return iqr
    std = float(series.std(ddof=1)) if len(series) > 1 else 0.0
    if std > 1e-9:
        return std
    return 1.0


def evaluate_numerical(
    real_df: pd.DataFrame,
    synthetic_df: pd.DataFrame,
    columns: list[str],
) -> dict[str, Any]:
    """Compare numerical distributions using KS statistic, Wasserstein distance, and moments."""
    per_column: dict[str, dict[str, Any]] = {}
    scores: list[float] = []

    for col in columns:
        r = pd.to_numeric(real_df[col], errors="coerce").dropna()
        s = pd.to_numeric(synthetic_df[col], errors="coerce").dropna()
        if len(r) == 0 or len(s) == 0:
            continue

        ks_res = ks_2samp(r.to_numpy(dtype=float), s.to_numpy(dtype=float))
        ks_stat = float(ks_res.statistic)
        ks_pval = float(ks_res.pvalue)
        ks_sim = max(0.0, min(1.0, 1.0 - ks_stat))

        w_dist = float(wasserstein_distance(r.to_numpy(dtype=float), s.to_numpy(dtype=float)))
        scale = _scale_factor(r)
        norm_w = w_dist / scale
        w_sim = 1.0 / (1.0 + norm_w)

        r_mean, s_mean = float(r.mean()), float(s.mean())
        r_std = float(r.std(ddof=1)) if len(r) > 1 else 0.0
        s_std = float(s.std(ddof=1)) if len(s) > 1 else 0.0

        col_score = 0.5 * ks_sim + 0.5 * w_sim
        scores.append(col_score)

        per_column[col] = {
            "ks_statistic": round(ks_stat, 6),
            "ks_p_value": round(ks_pval, 6),
            "ks_similarity": round(ks_sim, 6),
            "wasserstein_distance": round(w_dist, 6),
            "normalized_wasserstein": round(norm_w, 6),
            "wasserstein_similarity": round(w_sim, 6),
            "real_mean": round(r_mean, 6),
            "synthetic_mean": round(s_mean, 6),
            "mean_difference": round(abs(r_mean - s_mean), 6),
            "real_std": round(r_std, 6),
            "synthetic_std": round(s_std, 6),
            "std_difference": round(abs(r_std - s_std), 6),
            "score": round(col_score, 6),
        }

    overall = round(float(np.mean(scores)), 6) if scores else None
    return {
        "applicable": len(scores) > 0,
        "score": overall,
        "columns": per_column,
    }
