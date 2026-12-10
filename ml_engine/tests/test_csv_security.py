from pathlib import Path

import numpy as np
import pandas as pd

from synthforge_engine.differential_privacy.schemas import DPConfig
from synthforge_engine.differential_privacy.synthesizer import run_dp_synthesis_file
from synthforge_engine.ingestion.csv_security import (
    sanitize_dataframe_for_csv,
    write_safe_csv,
)
from synthforge_engine.ingestion.loader import load_dataset
from synthforge_engine.preprocessing.pipeline import (
    PreprocessingConfig,
    run_preprocessing_file,
)
from synthforge_engine.synthesis.registry import run_synthesis_file
from synthforge_engine.synthesis.schemas import SynthesisRequest


def test_sanitize_dataframe_for_csv_preserves_dtypes_and_neutralizes_formulas():
    df = pd.DataFrame(
        {
            "formula": [
                "=1+1",
                "+cmd",
                "-cmd",
                "@SUM(A1:A5)",
                "  =1+1",
                "\t=1+1",
                "\r+1",
                "\tbenign",
                "benign text",
                "'=already_safe",
                None,
            ],
            "num": [-42.5, 0.0, 10.2, -1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, np.nan],
            "flag": [True, False, True, False, True, False, True, False, True, False, True],
            "ts": pd.date_range("2026-01-01", periods=11, freq="D"),
            "cat": pd.Series(
                ["=cat", "ok", "-x", "ok", "=cat", "ok", "ok", "ok", "ok", "ok", None],
                dtype="category",
            ),
        }
    )
    original_copy = df.copy(deep=True)

    sanitized = sanitize_dataframe_for_csv(df)

    # Original DataFrame is not mutated
    pd.testing.assert_frame_equal(df, original_copy)

    # Numeric, boolean, and datetime dtypes preserved
    assert pd.api.types.is_numeric_dtype(sanitized["num"].dtype)
    assert sanitized["num"].iloc[0] == -42.5
    assert pd.api.types.is_bool_dtype(sanitized["flag"].dtype)
    assert pd.api.types.is_datetime64_any_dtype(sanitized["ts"].dtype)

    # Formula triggers neutralized without double-prefixing
    assert sanitized["formula"].iloc[0] == "'=1+1"
    assert sanitized["formula"].iloc[1] == "'+cmd"
    assert sanitized["formula"].iloc[2] == "'-cmd"
    assert sanitized["formula"].iloc[3] == "'@SUM(A1:A5)"
    assert sanitized["formula"].iloc[4] == "'  =1+1"
    assert sanitized["formula"].iloc[5] == "'\t=1+1"
    assert sanitized["formula"].iloc[6] == "'\r+1"
    assert sanitized["formula"].iloc[7] == "'\tbenign"
    assert sanitized["formula"].iloc[8] == "benign text"
    assert sanitized["formula"].iloc[9] == "'=already_safe"
    assert pd.isna(sanitized["formula"].iloc[10])

    # Categorical neutralized
    assert sanitized["cat"].iloc[0] == "'=cat"
    assert sanitized["cat"].iloc[1] == "ok"
    assert sanitized["cat"].iloc[2] == "'-x"
    assert pd.isna(sanitized["cat"].iloc[10])


def test_write_safe_csv_and_all_exporters_neutralize_formulas(tmp_path: Path):
    src = tmp_path / "input.csv"
    raw_df = pd.DataFrame(
        {
            "label": ["=1+1", "  @SUM(1,2)", "safe", "-cmd"] * 10,
            "score": [-10.5, 20.0, 30.5, -5.25] * 10,
        }
    )
    raw_df.to_csv(src, index=False)

    # 1. Direct write_safe_csv + readable by load_dataset
    direct_out = tmp_path / "direct.csv"
    write_safe_csv(raw_df, direct_out)
    loaded = load_dataset(direct_out, file_format="csv")
    assert loaded["label"].iloc[0] == "'=1+1"
    assert loaded["label"].iloc[1] == "'  @SUM(1,2)"
    assert loaded["label"].iloc[2] == "safe"
    assert loaded["label"].iloc[3] == "'-cmd"
    assert loaded["score"].iloc[0] == -10.5

    # 2. Preprocessing exporter
    prep_out = tmp_path / "prep.csv"
    run_preprocessing_file(
        input_path=src,
        output_path=prep_out,
        config=PreprocessingConfig(output_format="csv"),
        input_format="csv",
    )
    prep_text = prep_out.read_text(encoding="utf-8")
    assert "'=1+1" in prep_text
    assert "'  @SUM(1,2)" in prep_text

    # 3. Standard synthesis exporter
    syn_out = tmp_path / "syn.csv"
    run_synthesis_file(
        input_path=src,
        output_path=syn_out,
        request=SynthesisRequest(
            algorithm="gaussian_copula",
            num_rows=20,
            random_seed=42,
            output_format="csv",
        ),
        input_format="csv",
    )
    syn_df = load_dataset(syn_out, file_format="csv")
    for val in syn_df["label"].dropna():
        assert not str(val).lstrip().startswith(("=", "+", "-", "@"))

    # 4. DP-VAE exporter
    dp_out = tmp_path / "dp.csv"
    run_dp_synthesis_file(
        input_path=src,
        output_path=dp_out,
        config=DPConfig(
            num_rows=10,
            target_epsilon=5.0,
            delta=1e-3,
            epochs=2,
            batch_size=16,
            categorical_vocabularies={"label": ["=1+1", "  @SUM(1,2)", "safe", "-cmd"]},
            numerical_bounds={"score": (-20.0, 40.0)},
            output_format="csv",
        ),
        input_format="csv",
    )
    dp_df = load_dataset(dp_out, file_format="csv")
    for val in dp_df["label"].dropna():
        assert not str(val).lstrip().startswith(("=", "+", "-", "@"))
