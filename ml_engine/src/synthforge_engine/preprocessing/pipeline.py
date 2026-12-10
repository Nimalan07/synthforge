from pathlib import Path
from typing import Any

import pandas as pd

from synthforge_engine.ingestion.csv_security import write_safe_csv
from synthforge_engine.ingestion.loader import load_dataset
from synthforge_engine.preprocessing.duplicates import handle_duplicates
from synthforge_engine.preprocessing.encoding import (
    fit_transform_encoding,
    transform_encoding,
)
from synthforge_engine.preprocessing.missing_values import handle_missing_values
from synthforge_engine.preprocessing.scaling import (
    fit_transform_scaling,
    transform_scaling,
)
from synthforge_engine.preprocessing.schemas import PreprocessingConfig
from synthforge_engine.preprocessing.type_conversion import apply_type_conversions


class PreprocessingPipeline:
    """Configurable, reproducible preprocessing pipeline."""

    def __init__(self, config: PreprocessingConfig | dict[str, Any] | None = None):
        if isinstance(config, PreprocessingConfig):
            self.config = config
        else:
            self.config = PreprocessingConfig.from_dict(config)
        self.encoding_state: dict[str, Any] = {"strategy": "none"}
        self.scaling_state: dict[str, Any] = {"strategy": "none"}

    def fit_transform(self, df: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, Any]]:
        rows_before = int(len(df))
        cols_before = int(len(df.columns))

        out, type_meta = apply_type_conversions(df, self.config.type_conversion)
        out, missing_meta = handle_missing_values(out, self.config.missing_values)
        out, dup_meta = handle_duplicates(out, self.config.duplicates)
        out, self.encoding_state, enc_meta = fit_transform_encoding(out, self.config.encoding)
        out, self.scaling_state, scale_meta = fit_transform_scaling(out, self.config.scaling)

        report = {
            "row_count_before": rows_before,
            "row_count_after": int(len(out)),
            "column_count_before": cols_before,
            "column_count_after": int(len(out.columns)),
            "steps": {
                "type_conversion": type_meta,
                "missing_values": missing_meta,
                "duplicates": dup_meta,
                "encoding": enc_meta,
                "scaling": scale_meta,
            },
        }
        return out, report

    def transform(self, df: pd.DataFrame) -> pd.DataFrame:
        """Apply fitted encoders and scalers to a new split without re-fitting."""
        out, _ = apply_type_conversions(df, self.config.type_conversion)
        out, _ = handle_missing_values(out, self.config.missing_values)
        out = transform_encoding(out, self.encoding_state)
        out = transform_scaling(out, self.scaling_state)
        return out


def run_preprocessing_file(
    input_path: str | Path,
    output_path: str | Path,
    config: PreprocessingConfig | dict[str, Any] | None = None,
    input_format: str | None = None,
) -> dict[str, Any]:
    """Load dataset, run preprocessing pipeline, and write processed artifact."""
    cfg = (
        config
        if isinstance(config, PreprocessingConfig)
        else PreprocessingConfig.from_dict(config)
    )
    out_fmt = cfg.output_format.lower()
    if out_fmt not in {"parquet", "csv"}:
        raise ValueError(f"Unsupported output format: {cfg.output_format}")

    df = load_dataset(input_path, file_format=input_format)
    pipeline = PreprocessingPipeline(cfg)
    processed_df, report = pipeline.fit_transform(df)

    dest = Path(output_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if out_fmt == "parquet":
        processed_df.to_parquet(dest, index=False)
    else:
        write_safe_csv(processed_df, dest, index=False)

    report["output_format"] = out_fmt
    report["output_file_size_bytes"] = int(dest.stat().st_size)
    return report
