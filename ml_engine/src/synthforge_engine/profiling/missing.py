from typing import Any

import pandas as pd


def analyze_missing(df: pd.DataFrame) -> dict[str, Any]:
    """Compute dataset-wide and per-column missing-value statistics."""
    row_count = int(len(df))
    col_count = int(len(df.columns))
    total_cells = row_count * col_count
    missing_per_col = df.isna().sum()
    total_missing = int(missing_per_col.sum())

    columns = {}
    for col in df.columns:
        miss = int(missing_per_col[col])
        pct = round((miss / row_count * 100.0), 4) if row_count > 0 else 0.0
        columns[str(col)] = {
            "missing_count": miss,
            "missing_percentage": pct,
            "non_null_count": row_count - miss,
        }

    return {
        "total_cells": total_cells,
        "missing_cells": total_missing,
        "missing_percentage": (
            round((total_missing / total_cells * 100.0), 4) if total_cells > 0 else 0.0
        ),
        "columns": columns,
    }
