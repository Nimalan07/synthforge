import pandas as pd

from synthforge_engine.evaluation.schema_comparison import compare_schemas


def test_schema_comparison_warnings_for_missing_empty_and_small():
    real = pd.DataFrame(
        {"age": [20, 30, 40], "dept": ["IT", "HR", "IT"], "empty": [None, None, None]}
    )
    syn = pd.DataFrame(
        {"age": [22, 32, 42], "extra": [1, 2, 3], "empty": [None, None, None]}
    )

    comp = compare_schemas(real, syn, min_sample_size=10)
    assert comp["missing_in_synthetic"] == ["dept"]
    assert comp["extra_in_synthetic"] == ["extra"]
    assert comp["empty_columns"] == ["empty"]
    assert comp["compatible_numerical"] == ["age"]
    assert any("missing in synthetic" in w.lower() for w in comp["warnings"])
    assert any("small dataset" in w.lower() for w in comp["warnings"])
