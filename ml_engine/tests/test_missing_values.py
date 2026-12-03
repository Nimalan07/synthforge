import pandas as pd

from synthforge_engine.preprocessing.missing_values import handle_missing_values
from synthforge_engine.preprocessing.schemas import MissingValueConfig


def test_mean_median_mode_constant_imputation():
    df = pd.DataFrame(
        {
            "num_mean": [10.0, 20.0, None, 30.0],
            "num_median": [1.0, 2.0, 100.0, None],
            "cat_mode": ["A", "A", "B", None],
            "const_col": ["x", None, "y", "z"],
        }
    )
    cfg = MissingValueConfig(
        column_strategies={
            "num_mean": "mean",
            "num_median": "median",
            "cat_mode": "mode",
            "const_col": "constant",
        },
        fill_value="unknown",
    )
    out, meta = handle_missing_values(df, cfg)
    assert meta["remaining_missing_cells"] == 0
    assert out["num_mean"].iloc[2] == 20.0
    assert out["num_median"].iloc[3] == 2.0
    assert out["cat_mode"].iloc[3] == "A"
    assert out["const_col"].iloc[1] == "unknown"


def test_drop_columns_and_rows_by_threshold():
    df = pd.DataFrame(
        {
            "mostly_empty": [None, None, None, 1.0],
            "good": [1.0, 2.0, None, 4.0],
        }
    )
    cfg = MissingValueConfig(
        strategy="drop_rows",
        drop_column_threshold=0.5,
    )
    out, meta = handle_missing_values(df, cfg)
    assert meta["dropped_columns"] == ["mostly_empty"]
    assert meta["rows_dropped"] == 1
    assert list(out.columns) == ["good"]
    assert len(out) == 3
