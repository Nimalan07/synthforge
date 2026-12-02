from typing import Any

import pandas as pd


def profile_categorical(
    df: pd.DataFrame,
    schema: dict[str, dict[str, Any]],
    top_n: int = 10,
) -> dict[str, dict[str, Any]]:
    """Analyze distributions and cardinality for categorical-like columns."""
    results: dict[str, dict[str, Any]] = {}
    cat_types = {"categorical", "binary", "boolean", "text", "identifier"}

    for col, meta in schema.items():
        if meta["inferred_type"] not in cat_types:
            continue
        non_null = df[col].dropna()
        total = int(len(non_null))
        if total == 0:
            continue

        counts = non_null.astype(str).value_counts()
        unique_count = int(len(counts))
        top_items = [
            {
                "value": str(val),
                "count": int(cnt),
                "percentage": round(float(cnt) / total * 100.0, 4),
            }
            for val, cnt in counts.head(top_n).items()
        ]

        results[col] = {
            "count": total,
            "unique_count": unique_count,
            "cardinality_ratio": round(unique_count / total, 6),
            "most_frequent": top_items[0] if top_items else None,
            "top_categories": top_items,
        }

    return results
