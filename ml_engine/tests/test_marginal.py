import numpy as np
import pandas as pd

from synthforge_engine.synthesis.marginal import (
    CategoricalMarginal,
    NumericalMarginal,
)


def test_numerical_marginal_roundtrip_and_bounds():
    rng = np.random.default_rng(42)
    series = pd.Series([10.0, 20.0, 30.0, 40.0, 50.0], name="score")
    marginal = NumericalMarginal().fit(series)

    z = marginal.to_gaussian(series, rng)
    assert np.all(np.isfinite(z))

    samples = marginal.from_gaussian(rng.normal(0.0, 1.0, size=500), rng)
    assert samples.min() >= 10.0
    assert samples.max() <= 50.0
    assert abs(samples.mean() - 30.0) < 5.0


def test_categorical_marginal_frequency_intervals():
    rng = np.random.default_rng(7)
    series = pd.Series(["IT"] * 70 + ["HR"] * 20 + ["Finance"] * 10, name="dept")
    marginal = CategoricalMarginal().fit(series)

    z = marginal.to_gaussian(series, rng)
    assert np.all(np.isfinite(z))

    samples = marginal.from_gaussian(rng.normal(0.0, 1.0, size=1000), rng)
    assert set(samples.unique()).issubset({"IT", "HR", "Finance"})
    it_ratio = (samples == "IT").mean()
    assert 0.60 < it_ratio < 0.80
