from typing import Any

import pandas as pd


def analyze_duplicates(df: pd.DataFrame) -> dict[str, Any]:
    """Identify duplicate rows in a DataFrame."""
    total_rows = int(len(df))
    duplicate_rows = int(df.duplicated().sum()) if total_rows > 0 else 0
    unique_rows = total_rows - duplicate_rows
    duplicate_pct = (
        round((duplicate_rows / total_rows * 100.0), 4) if total_rows > 0 else 0.0
    )

    return {
        "total_rows": total_rows,
        "duplicate_rows": duplicate_rows,
        "unique_rows": unique_rows,
        "duplicate_percentage": duplicate_pct,
    }
