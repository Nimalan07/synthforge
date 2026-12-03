import pandas as pd

from synthforge_engine.evaluation.categorical import evaluate_categorical


def test_identical_and_disjoint_categorical_distributions():
    real = pd.DataFrame({"dept": ["IT", "IT", "HR", "Finance"]})
    syn_same = pd.DataFrame({"dept": ["IT", "IT", "HR", "Finance"]})
    syn_diff = pd.DataFrame({"dept": ["Legal", "Ops"]})

    res_same = evaluate_categorical(real, syn_same, ["dept"])
    assert res_same["columns"]["dept"]["tvd"] == 0.0
    assert res_same["columns"]["dept"]["category_coverage"] == 1.0
    assert res_same["score"] == 1.0

    res_diff = evaluate_categorical(real, syn_diff, ["dept"])
    assert res_diff["columns"]["dept"]["tvd"] == 1.0
    assert res_diff["columns"]["dept"]["category_coverage"] == 0.0
    assert res_diff["score"] == 0.0
    assert len(res_diff["columns"]["dept"]["missing_categories"]) == 3
    assert set(res_diff["columns"]["dept"]["unseen_categories"]) == {"Legal", "Ops"}
