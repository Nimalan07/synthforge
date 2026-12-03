import numpy as np
import pandas as pd
import pytest

from synthforge_engine.synthesis import (
    SynthesisRequest,
    TVAEConfig,
    TVAESynthesizer,
    build_generator,
    get_generator,
    run_synthesis_file,
)


def _make_sample_df(n: int = 40) -> pd.DataFrame:
    rng = np.random.default_rng(19)
    return pd.DataFrame(
        {
            "customer_id": np.arange(1, n + 1),
            "age": rng.integers(20, 65, size=n),
            "salary": rng.normal(60000, 10000, size=n).round(2),
            "segment": rng.choice(["Retail", "SMB", "Enterprise"], size=n, p=[0.6, 0.3, 0.1]),
            "is_active": rng.choice([True, False], size=n, p=[0.75, 0.25]),
        }
    )


def test_tvae_basic_numerical_categorical_types_and_privacy():
    df = _make_sample_df(40)
    cfg = TVAEConfig(epochs=3, batch_size=20, loss_factor=2, random_seed=42)
    res = TVAESynthesizer(cfg).fit_sample(df, num_rows=30)
    syn = res.synthetic_df

    assert len(syn) == 30
    assert "customer_id" not in syn.columns
    assert res.metadata["excluded_columns"]["customer_id"] == "identifier"
    assert pd.api.types.is_integer_dtype(syn["age"])
    assert pd.api.types.is_numeric_dtype(syn["salary"])
    assert np.all(np.isfinite(syn["salary"].to_numpy(dtype=float)))
    assert set(syn["segment"].unique()).issubset({"Retail", "SMB", "Enterprise"})
    assert set(syn["is_active"].unique()).issubset({True, False})
    assert "not provide differential privacy" in res.metadata["privacy_notice"].lower()


def test_tvae_missing_values_constant_and_all_null_columns():
    df = pd.DataFrame(
        {
            "num_miss": [10.0, 20.0, np.nan, 40.0, 50.0, np.nan, 30.0, 25.0] * 3,
            "cat_miss": ["Unknown", "B", None, "Unknown", "B", "C", None, "B"] * 3,
            "const_col": [99, 99, 99, 99, 99, 99, 99, 99] * 3,
            "all_null": [None, None, None, None, None, None, None, None] * 3,
        }
    )
    cfg = TVAEConfig(
        epochs=3,
        batch_size=20,
        random_seed=11,
        preserve_missingness=True,
    )
    res = TVAESynthesizer(cfg).fit_sample(df, num_rows=25)
    syn = res.synthetic_df

    assert len(syn) == 25
    assert "all_null" not in syn.columns
    assert res.metadata["excluded_columns"]["all_null"] == "empty"
    assert (syn["const_col"] == 99).all()
    assert set(syn["cat_miss"].dropna().unique()).issubset({"Unknown", "B", "C"})
    assert not any(c.startswith("__sf_miss_") for c in syn.columns)


def test_tvae_config_validation_and_errors():
    with pytest.raises(ValueError, match="batch_size"):
        TVAEConfig(batch_size=0)

    with pytest.raises(ValueError, match="loss_factor"):
        TVAEConfig(loss_factor=0)

    with pytest.raises(ValueError, match="epochs"):
        TVAEConfig(epochs=0)

    with pytest.raises(ValueError, match="Unsupported parameters"):
        build_generator(
            SynthesisRequest(
                algorithm="tvae",
                num_rows=10,
                parameters={"unknown_flag": True},
            )
        )


def test_tvae_reproducibility_and_file_outputs(tmp_path):
    df = _make_sample_df(30)
    assert get_generator("tvae") is TVAESynthesizer

    res1 = TVAESynthesizer(
        TVAEConfig(epochs=2, batch_size=20, random_seed=123)
    ).fit_sample(df, num_rows=15)
    res2 = TVAESynthesizer(
        TVAEConfig(epochs=2, batch_size=20, random_seed=123)
    ).fit_sample(df, num_rows=15)
    pd.testing.assert_frame_equal(res1.synthetic_df, res2.synthetic_df)

    csv_in = tmp_path / "in.csv"
    df.to_csv(csv_in, index=False)

    csv_out = tmp_path / "out.csv"
    pq_out = tmp_path / "out.parquet"

    meta_csv = run_synthesis_file(
        csv_in,
        csv_out,
        SynthesisRequest(
            algorithm="tvae",
            num_rows=12,
            random_seed=42,
            parameters={"epochs": 2, "batch_size": 20},
            output_format="csv",
        ),
    )
    assert csv_out.is_file()
    assert meta_csv["rows_generated"] == 12

    meta_pq = run_synthesis_file(
        csv_in,
        pq_out,
        SynthesisRequest(
            algorithm="tvae",
            num_rows=12,
            random_seed=42,
            parameters={"epochs": 2, "batch_size": 20},
            output_format="parquet",
        ),
    )
    assert pq_out.is_file()
    assert meta_pq["artifact_format"] == "parquet"
