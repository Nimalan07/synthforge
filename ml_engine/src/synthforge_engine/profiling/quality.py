from typing import Any

import pandas as pd


def analyze_quality(
    df: pd.DataFrame,
    schema: dict[str, dict[str, Any]],
    missing_report: dict[str, Any],
    duplicate_report: dict[str, Any],
) -> dict[str, Any]:
    """Generate a dataset-level data quality summary."""
    empty_columns = [
        col for col, meta in schema.items() if meta["inferred_type"] == "empty"
    ]
    mixed_type_columns = [
        col for col, meta in schema.items() if meta.get("is_mixed_type")
    ]
    constant_columns = [
        str(col)
        for col in df.columns
        if df[col].nunique(dropna=True) == 1
    ]
    high_missing_columns = [
        col
        for col, stats in missing_report["columns"].items()
        if stats["missing_percentage"] > 50.0
    ]

    warnings: list[str] = []
    if empty_columns:
        warnings.append(f"Empty columns detected: {', '.join(empty_columns)}")
    if constant_columns:
        warnings.append(f"Constant columns detected: {', '.join(constant_columns)}")
    if mixed_type_columns:
        warnings.append(f"Mixed-type columns detected: {', '.join(mixed_type_columns)}")
    if duplicate_report["duplicate_rows"] > 0:
        warnings.append(
            f"{duplicate_report['duplicate_rows']} duplicate rows detected"
        )
    if high_missing_columns:
        warnings.append(
            f"High missingness (>50%) in: {', '.join(high_missing_columns)}"
        )

    completeness_score = round(100.0 - missing_report["missing_percentage"], 4)

    return {
        "completeness_score": completeness_score,
        "empty_columns": empty_columns,
        "constant_columns": constant_columns,
        "mixed_type_columns": mixed_type_columns,
        "high_missing_columns": high_missing_columns,
        "duplicate_row_count": duplicate_report["duplicate_rows"],
        "warnings": warnings,
    }
