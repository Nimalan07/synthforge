import numpy as np
import pandas as pd
import pytest

from synthforge_engine.synthesis import GaussianCopulaConfig, GaussianCopulaSynthesizer
from synthforge_engine.utility import UtilityConfig, evaluate_utility_dataframes
from synthforge_engine.utility.preprocessing import fit_transform_features


def test_utility_classification_tstr_vs_trtr():
    rng = np.random.default_rng(42)
    n = 160
    age = rng.integers(20, 65, size=n)
    income = age * 1500 + rng.normal(0, 4000, size=n)
    dept = rng.choice(["IT", "HR", "Finance"], size=n)
    purchased = ((age > 38) & (income > 55000)).astype(int)

    real_df = pd.DataFrame(
        {
            "age": age,
            "income": income,
            "dept": dept,
            "purchased": purchased,
        }
    )
    syn_df = GaussianCopulaSynthesizer(
        GaussianCopulaConfig(random_seed=42)
    ).fit_sample(real_df, num_rows=160).synthetic_df

    report = evaluate_utility_dataframes(
        real_df,
        syn_df,
        UtilityConfig(target_column="purchased", task_type="classification", random_seed=42),
    )

    assert report["task_type"] == "classification"
    assert report["real_test_rows"] == 32
    assert report["trtr"]["accuracy"] > 0.7
    assert report["tstr"]["f1"] > 0.5
    assert report["tstr"]["roc_auc"] is not None
    assert 0.0 <= report["utility_score"] <= 100.0
    assert "does not establish privacy" in report["privacy_notice"].lower()


def test_utility_regression_tstr_vs_trtr():
    rng = np.random.default_rng(7)
    n = 150
    x1 = rng.normal(10, 3, size=n)
    x2 = rng.normal(5, 1.5, size=n)
    y = 3.0 * x1 - 2.0 * x2 + rng.normal(0, 1.0, size=n)

    real_df = pd.DataFrame({"x1": x1, "x2": x2, "y": y})
    syn_df = GaussianCopulaSynthesizer(
        GaussianCopulaConfig(random_seed=7)
    ).fit_sample(real_df, num_rows=150).synthetic_df

    report = evaluate_utility_dataframes(
        real_df,
        syn_df,
        UtilityConfig(
            target_column="y",
            task_type="regression",
            model_family="linear",
            random_seed=7,
        ),
    )

    assert report["task_type"] == "regression"
    assert report["trtr"]["r2"] > 0.8
    assert report["tstr"]["r2"] > 0.5
    assert report["tstr"]["mae"] >= 0.0
    assert report["tstr"]["rmse"] >= 0.0
    assert report["utility_score"] > 50.0


def test_preprocessing_no_leakage_from_test_set():
    train = pd.DataFrame({"num": [0.0, 10.0, 20.0], "cat": ["A", "B", "A"]})
    # Extreme outlier and unseen category in test set must NOT shift train scaling
    test = pd.DataFrame({"num": [100000.0], "cat": ["UNSEEN"]})

    x_train, x_test = fit_transform_features(train, test, ["num", "cat"])
    assert np.isclose(x_train[:, 0].mean(), 0.0, atol=1e-6)
    assert x_test[0, 0] > 100.0
    # Unseen category maps to all-zero one-hot columns
    assert np.allclose(x_test[0, 1:], 0.0)


def test_utility_edge_cases_and_validation():
    df = pd.DataFrame({"a": range(20), "target": [0, 1] * 10})
    with pytest.raises(ValueError, match="not found"):
        evaluate_utility_dataframes(df, df, UtilityConfig(target_column="missing"))

    with pytest.raises(ValueError, match="test_size"):
        UtilityConfig(target_column="target", test_size=0.9)
