from pathlib import Path

import pandas as pd


def load_dataset(file_path: str | Path, file_format: str | None = None) -> pd.DataFrame:
    """Load a CSV or Parquet dataset from disk into a DataFrame."""
    path = Path(file_path)
    if not path.is_file():
        raise FileNotFoundError(f"Dataset file not found: {path}")

    fmt = (file_format or path.suffix.lstrip(".")).lower()
    if fmt == "csv":
        df = pd.read_csv(path)
    elif fmt == "parquet":
        df = pd.read_parquet(path)
    else:
        raise ValueError(f"Unsupported file format: {fmt}")

    if len(df.columns) == 0:
        raise ValueError("Dataset contains no columns")

    return df
