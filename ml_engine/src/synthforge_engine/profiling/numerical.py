import math
from typing import Any

import pandas as pd


def _safe_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return None if (math.isnan(f) or math.isinf(f)) else round(f, 6)


def profile_numerical(
    df: pd.DataFrame,
    schema: dict[str, dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Compute descriptive statistics for numerical columns."""
    results: dict[str, dict[str, Any]] = {}

    for col, meta in schema.items():
        if meta["inferred_type"] not in {"numerical", "binary"}:
            continue
        series = pd.to_numeric(df[col], errors="coerce").dropna()
        if len(series) == 0:
            continue

        results[col] = {
            "count": int(len(series)),
            "mean": _safe_float(series.mean()),
            "median": _safe_float(series.median()),
            "std": _safe_float(series.std(ddof=1)) if len(series) > 1 else 0.0,
            "min": _safe_float(series.min()),
            "max": _safe_float(series.max()),
            "q1": _safe_float(series.quantile(0.25)),
            "q3": _safe_float(series.quantile(0.75)),
            "skewness": _safe_float(series.skew()) if len(series) > 2 else None,
            "kurtosis": _safe_float(series.kurtosis()) if len(series) > 3 else None,
        }

    return results
