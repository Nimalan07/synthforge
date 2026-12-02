from pathlib import Path
from typing import Any

import pandas as pd

from synthforge_engine.ingestion.loader import load_dataset
from synthforge_engine.profiling.categorical import profile_categorical
from synthforge_engine.profiling.duplicates import analyze_duplicates
from synthforge_engine.profiling.missing import analyze_missing
from synthforge_engine.profiling.numerical import profile_numerical
from synthforge_engine.profiling.pii import detect_pii
from synthforge_engine.profiling.quality import analyze_quality
from synthforge_engine.profiling.schema import detect_schema


def profile_dataframe(df: pd.DataFrame) -> dict[str, Any]:
    """Run the full profiling pipeline on an in-memory DataFrame."""
    schema = detect_schema(df)
    numerical = profile_numerical(df, schema)
    categorical = profile_categorical(df, schema)
    missing = analyze_missing(df)
    duplicates = analyze_duplicates(df)
    pii_warnings = detect_pii(df, schema)
    quality = analyze_quality(df, schema, missing, duplicates)

    return {
        "dimensions": {
            "row_count": int(len(df)),
            "column_count": int(len(df.columns)),
        },
        "schema": schema,
        "numerical": numerical,
        "categorical": categorical,
        "missing": missing,
        "duplicates": duplicates,
        "pii_warnings": pii_warnings,
        "quality": quality,
    }


def profile_file(file_path: str | Path, file_format: str | None = None) -> dict[str, Any]:
    """Load a dataset from disk and return its full statistical profile."""
    df = load_dataset(file_path, file_format=file_format)
    return profile_dataframe(df)
