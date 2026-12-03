from typing import Any

import numpy as np
import pandas as pd


def evaluate_categorical(
    real_df: pd.DataFrame,
    synthetic_df: pd.DataFrame,
    columns: list[str],
) -> dict[str, Any]:
    """Compare categorical distributions using Total Variation Distance (TVD) and coverage."""
    per_column: dict[str, dict[str, Any]] = {}
    scores: list[float] = []

    for col in columns:
        r = real_df[col].dropna().astype(str)
        s = synthetic_df[col].dropna().astype(str)
        if len(r) == 0 or len(s) == 0:
            continue

        r_probs = r.value_counts(normalize=True).to_dict()
        s_probs = s.value_counts(normalize=True).to_dict()

        real_cats = set(r_probs.keys())
        syn_cats = set(s_probs.keys())
        all_cats = sorted(real_cats | syn_cats)

        tvd = 0.5 * sum(abs(r_probs.get(c, 0.0) - s_probs.get(c, 0.0)) for c in all_cats)
        tvd = max(0.0, min(1.0, float(tvd)))
        tvd_sim = 1.0 - tvd
        coverage = len(real_cats & syn_cats) / len(real_cats) if real_cats else 1.0

        scores.append(tvd_sim)
        per_column[col] = {
            "tvd": round(tvd, 6),
            "tvd_similarity": round(tvd_sim, 6),
            "category_coverage": round(coverage, 6),
            "missing_categories": sorted(real_cats - syn_cats),
            "unseen_categories": sorted(syn_cats - real_cats),
            "real_frequencies": {k: round(float(v), 6) for k, v in r_probs.items()},
            "synthetic_frequencies": {k: round(float(v), 6) for k, v in s_probs.items()},
            "score": round(tvd_sim, 6),
        }

    overall = round(float(np.mean(scores)), 6) if scores else None
    return {
        "applicable": len(scores) > 0,
        "score": overall,
        "columns": per_column,
    }
