import pandas as pd

from synthforge_engine.evaluation.missingness import evaluate_missingness


def test_missingness_difference_detected():
    real = pd.DataFrame({"a": [1.0, None, 3.0, 4.0], "b": [1, 2, 3, 4]})
    syn = pd.DataFrame({"a": [1.0, None, None, None], "b": [1, 2, 3, 4]})

    res = evaluate_missingness(real, syn, ["a", "b"])
    assert res["applicable"] is True
    assert res["columns"]["a"]["real_missing_pct"] == 25.0
    assert res["columns"]["a"]["synthetic_missing_pct"] == 75.0
    assert res["columns"]["a"]["abs_difference_pct"] == 50.0
    assert res["score"] < 1.0
