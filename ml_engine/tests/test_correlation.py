import pandas as pd

from synthforge_engine.evaluation.correlation import evaluate_correlation


def test_identical_and_inverted_correlations():
    real = pd.DataFrame({"a": [1, 2, 3, 4, 5], "b": [10, 20, 30, 40, 50]})
    syn_inv = pd.DataFrame({"a": [1, 2, 3, 4, 5], "b": [50, 40, 30, 20, 10]})

    res_same = evaluate_correlation(real, real.copy(), ["a", "b"])
    assert res_same["applicable"] is True
    assert res_same["score"] == 1.0

    res_inv = evaluate_correlation(real, syn_inv, ["a", "b"])
    assert res_inv["applicable"] is True
    assert res_inv["score"] == 0.0


def test_single_column_correlation_not_applicable():
    df = pd.DataFrame({"a": [1, 2, 3]})
    res = evaluate_correlation(df, df.copy(), ["a"])
    assert res["applicable"] is False
    assert res["score"] is None
