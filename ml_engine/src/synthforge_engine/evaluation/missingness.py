from typing import Any

import numpy as np
import pandas as pd


def evaluate_missingness(
    real_df: pd.DataFrame,
    synthetic_df: pd.DataFrame,
    common_columns: list[str],
) -> dict[str, Any]:
    """Compare column-level missing-value percentages between real and synthetic datasets."""
    if not common_columns:
        return {"applicable": False, "score": None, "columns": {}}

    per_column: dict[str, dict[str, float]] = {}
    diffs: list[float] = []

    for col in common_columns:
        r_pct = float(real_df[col].isna().mean() * 100.0) if len(real_df) > 0 else 0.0
        s_pct = float(synthetic_df[col].isna().mean() * 100.0) if len(synthetic_df) > 0 else 0.0
        abs_diff = abs(r_pct - s_pct)
        diffs.append(abs_diff / 100.0)
        per_column[col] = {
            "real_missing_pct": round(r_pct, 4),
            "synthetic_missing_pct": round(s_pct, 4),
            "abs_difference_pct": round(abs_diff, 4),
        }

    score = max(0.0, min(1.0, 1.0 - float(np.mean(diffs))))
    return {
        "applicable": True,
        "score": round(score, 6),
        "columns": per_column,
    }
