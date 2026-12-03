from typing import Any

import pandas as pd

from synthforge_engine.preprocessing.schemas import DuplicateConfig


def handle_duplicates(
    df: pd.DataFrame,
    config: DuplicateConfig,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Detect and optionally remove duplicate rows."""
    out = df.copy()
    rows_before = int(len(out))
    subset = [c for c in config.subset if c in out.columns] if config.subset else None
    detected = int(out.duplicated(subset=subset, keep=config.keep).sum()) if rows_before > 0 else 0

    rows_removed = 0
    if config.remove_duplicates and detected > 0:
        out = out.drop_duplicates(subset=subset, keep=config.keep).reset_index(drop=True)
        rows_removed = rows_before - int(len(out))

    return out, {
        "duplicate_rows_detected": detected,
        "rows_removed": rows_removed,
        "rows_before": rows_before,
        "rows_after": int(len(out)),
    }
