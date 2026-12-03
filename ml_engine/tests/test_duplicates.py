import pandas as pd

from synthforge_engine.preprocessing.duplicates import handle_duplicates
from synthforge_engine.preprocessing.schemas import DuplicateConfig


def test_detect_and_remove_duplicates():
    df = pd.DataFrame(
        {
            "id": [1, 2, 2, 3],
            "val": ["a", "b", "b", "c"],
        }
    )
    out_keep, meta_keep = handle_duplicates(df, DuplicateConfig(remove_duplicates=False))
    assert meta_keep["duplicate_rows_detected"] == 1
    assert meta_keep["rows_removed"] == 0
    assert len(out_keep) == 4

    out_rm, meta_rm = handle_duplicates(df, DuplicateConfig(remove_duplicates=True))
    assert meta_rm["duplicate_rows_detected"] == 1
    assert meta_rm["rows_removed"] == 1
    assert meta_rm["rows_after"] == 3
    assert len(out_rm) == 3
