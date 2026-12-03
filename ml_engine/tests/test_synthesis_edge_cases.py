import numpy as np
import pandas as pd
import pytest

from synthforge_engine.synthesis import (
    GaussianCopulaConfig,
    GaussianCopulaSynthesizer,
)
from synthforge_engine.synthesis.utils import stabilize_correlation_matrix


def test_missing_values_rate_preserved():
    rng = np.random.default_rng(10)
    vals = np.where(rng.random(400) < 0.25, np.nan, rng.normal(50, 10, 400))
    cats = np.where(rng.random(400) < 0.20, None, rng.choice(["A", "B"], 400))
    df = pd.DataFrame({"val": vals, "cat": cats})

    res = GaussianCopulaSynthesizer(
        GaussianCopulaConfig(random_seed=10, preserve_missingness=True)
    ).fit_sample(df, num_rows=500)

    syn = res.synthetic_df
    assert 0.15 < syn["val"].isna().mean() < 0.35
    assert 0.10 < syn["cat"].isna().mean() < 0.30


def test_constant_and_single_column_datasets():
    df_const = pd.DataFrame({"c": [42, 42, 42, 42], "x": [1.0, 2.0, 3.0, 4.0]})
    res_const = GaussianCopulaSynthesizer(
        GaussianCopulaConfig(random_seed=1)
    ).fit_sample(df_const, num_rows=20)
    assert (res_const.synthetic_df["c"] == 42).all()

    df_single = pd.DataFrame({"only_col": [10.0, 20.0, 30.0, 40.0]})
    res_single = GaussianCopulaSynthesizer(
        GaussianCopulaConfig(random_seed=1)
    ).fit_sample(df_single, num_rows=15)
    assert res_single.synthetic_df.shape == (15, 1)


def test_identifier_text_datetime_excluded_by_default():
    df = pd.DataFrame(
        {
            "customer_id": [1, 2, 3, 4, 5],
            "signup_date": [
                "2026-01-01",
                "2026-01-02",
                "2026-01-03",
                "2026-01-04",
                "2026-01-05",
            ],
            "age": [22, 35, 29, 45, 31],
        }
    )
    res = GaussianCopulaSynthesizer(
        GaussianCopulaConfig(random_seed=7)
    ).fit_sample(df, num_rows=10)

    assert list(res.synthetic_df.columns) == ["age"]
    assert res.metadata["excluded_columns"]["customer_id"] == "identifier"
    assert res.metadata["excluded_columns"]["signup_date"] == "datetime"


def test_invalid_configurations_and_unfitted_errors():
    with pytest.raises(ValueError, match="num_rows"):
        GaussianCopulaConfig(num_rows=0)

    with pytest.raises(ValueError, match="min_eigenvalue"):
        GaussianCopulaConfig(min_eigenvalue=-0.1)

    synth = GaussianCopulaSynthesizer()
    with pytest.raises(RuntimeError, match="must be fitted"):
        synth.sample(10)

    with pytest.raises(ValueError, match="empty"):
        synth.fit(pd.DataFrame())

    synth.fit(pd.DataFrame({"x": [1, 2, 3]}))
    with pytest.raises(ValueError, match="positive integer"):
        synth.sample(0)


def test_stabilize_non_psd_correlation_matrix():
    # Non-positive-semidefinite matrix (eigenvalue < 0)
    bad_corr = np.array(
        [
            [1.0, 0.9, 0.9],
            [0.9, 1.0, -0.9],
            [0.9, -0.9, 1.0],
        ]
    )
    fixed = stabilize_correlation_matrix(bad_corr, min_eigenvalue=1e-5)
    eigs = np.linalg.eigvalsh(fixed)
    assert np.all(eigs > 0)
    assert np.allclose(np.diag(fixed), 1.0)
