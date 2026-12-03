from typing import Any

import pandas as pd

from synthforge_engine.profiling.schema import detect_schema

NUMERIC_TYPES = {"numerical"}
CATEGORICAL_TYPES = {"categorical", "binary", "boolean"}


def compare_schemas(
    real_df: pd.DataFrame,
    synthetic_df: pd.DataFrame,
    min_sample_size: int = 10,
) -> dict[str, Any]:
    """Validate column alignment and type compatibility before metric computation."""
    real_schema = detect_schema(real_df)
    syn_schema = detect_schema(synthetic_df)

    real_cols = set(real_schema.keys())
    syn_cols = set(syn_schema.keys())

    common_columns = [str(c) for c in real_df.columns if str(c) in syn_cols]
    missing_in_synthetic = sorted(real_cols - syn_cols)
    extra_in_synthetic = sorted(syn_cols - real_cols)

    compatible_numerical: list[str] = []
    compatible_categorical: list[str] = []
    incompatible_columns: list[dict[str, str]] = []
    empty_columns: list[str] = []
    warnings: list[str] = []

    for col in common_columns:
        r_type = real_schema[col]["inferred_type"]
        s_type = syn_schema[col]["inferred_type"]

        if r_type == "empty" or s_type == "empty":
            empty_columns.append(col)
            continue

        # Allow binary numeric columns to be evaluated as numerical or categorical cleanly
        if (r_type in NUMERIC_TYPES and s_type in NUMERIC_TYPES) or (
            r_type == "binary"
            and pd.api.types.is_numeric_dtype(real_df[col])
            and s_type in (NUMERIC_TYPES | {"binary"})
        ):
            if r_type == "binary":
                compatible_categorical.append(col)
            else:
                compatible_numerical.append(col)
        elif r_type in CATEGORICAL_TYPES and s_type in CATEGORICAL_TYPES:
            compatible_categorical.append(col)
        elif (
            real_schema[col].get("is_mixed_type")
            and pd.to_numeric(real_df[col], errors="coerce").notna().mean() > 0.5
            and s_type in NUMERIC_TYPES
        ):
            compatible_numerical.append(col)
        else:
            incompatible_columns.append(
                {"column": col, "real_type": r_type, "synthetic_type": s_type}
            )

    if missing_in_synthetic:
        warnings.append(
            f"Columns missing in synthetic dataset: {', '.join(missing_in_synthetic)}"
        )
    if extra_in_synthetic:
        warnings.append(
            f"Extra columns in synthetic dataset: {', '.join(extra_in_synthetic)}"
        )
    if empty_columns:
        warnings.append(f"Empty columns skipped: {', '.join(empty_columns)}")
    if incompatible_columns:
        warnings.append(
            "Incompatible column types skipped: "
            + ", ".join(c["column"] for c in incompatible_columns)
        )
    if len(real_df) < min_sample_size or len(synthetic_df) < min_sample_size:
        warnings.append(
            f"Small dataset warning: statistical tests are less reliable below {min_sample_size} rows"
        )

    return {
        "common_columns": common_columns,
        "missing_in_synthetic": missing_in_synthetic,
        "extra_in_synthetic": extra_in_synthetic,
        "compatible_numerical": compatible_numerical,
        "compatible_categorical": compatible_categorical,
        "incompatible_columns": incompatible_columns,
        "empty_columns": empty_columns,
        "warnings": warnings,
    }
