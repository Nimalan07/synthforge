import pandas as pd

from synthforge_engine.evaluation.numerical import evaluate_numerical


def test_identical_numerical_distributions():
    df = pd.DataFrame({"age": [20, 30, 40, 50, 60]})
    res = evaluate_numerical(df, df.copy(), ["age"])
    assert res["applicable"] is True
    assert res["score"] == 1.0
    assert res["columns"]["age"]["ks_statistic"] == 0.0
    assert res["columns"]["age"]["wasserstein_distance"] == 0.0


def test_different_numerical_distributions_and_constant_column():
    real = pd.DataFrame({"x": [10, 20, 30, 40, 50], "const": [5, 5, 5, 5, 5]})
    syn = pd.DataFrame({"x": [1000, 2000, 3000, 4000, 5000], "const": [5, 5, 5, 5, 5]})
    res = evaluate_numerical(real, syn, ["x", "const"])
    assert res["columns"]["x"]["score"] < 0.3
    assert res["columns"]["const"]["score"] == 1.0
