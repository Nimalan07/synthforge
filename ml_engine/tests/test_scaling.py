import numpy as np
import pandas as pd

from synthforge_engine.preprocessing.scaling import (
    fit_transform_scaling,
    transform_scaling,
)
from synthforge_engine.preprocessing.schemas import ScalingConfig


def test_standard_minmax_robust_scalers():
    df = pd.DataFrame({"x": [10.0, 20.0, 30.0, 40.0]})

    std_out, std_state, _ = fit_transform_scaling(df, ScalingConfig(strategy="standard"))
    assert np.isclose(std_out["x"].mean(), 0.0, atol=1e-6)

    mm_out, _, _ = fit_transform_scaling(df, ScalingConfig(strategy="minmax"))
    assert mm_out["x"].min() == 0.0
    assert mm_out["x"].max() == 1.0

    rob_out, _, _ = fit_transform_scaling(df, ScalingConfig(strategy="robust"))
    assert np.isclose(rob_out["x"].median(), 0.0, atol=1e-6)

    new_df = pd.DataFrame({"x": [25.0]})
    new_scaled = transform_scaling(new_df, std_state)
    assert np.isclose(new_scaled["x"].iloc[0], 0.0, atol=1e-6)
