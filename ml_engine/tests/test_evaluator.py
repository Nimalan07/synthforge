import numpy as np
import pandas as pd
import pytest

from synthforge_engine.evaluation import evaluate_dataframes
from synthforge_engine.synthesis import GaussianCopulaConfig, GaussianCopulaSynthesizer


def test_evaluator_identical_and_real_gaussian_copula_output():
    rng = np.random.default_rng(42)
    age = rng.integers(22, 60, size=200)
    salary = age * 1500 + rng.normal(0, 2500, size=200)
    dept = rng.choice(["IT", "HR", "Finance"], size=200, p=[0.5, 0.3, 0.2])
    df = pd.DataFrame({"age": age, "salary": salary, "dept": dept})

    # Identical datasets -> 100.0
    identical = evaluate_dataframes(df, df.copy())
    assert identical["overall_score"] == 100.0
    assert "privacy" in identical["privacy_notice"].lower()

    # Real Gaussian Copula output -> high fidelity
    syn = GaussianCopulaSynthesizer(
        GaussianCopulaConfig(random_seed=42)
    ).fit_sample(df, num_rows=200).synthetic_df
    report = evaluate_dataframes(df, syn)
    assert report["overall_score"] > 75.0
    assert report["metrics"]["numerical_similarity"] > 0.75
    assert report["metrics"]["categorical_similarity"] > 0.80
    assert report["metrics"]["correlation_similarity"] > 0.75


def test_evaluator_renormalizes_when_no_categorical_columns():
    df = pd.DataFrame({"x": [1.0, 2.0, 3.0, 4.0], "y": [2.0, 4.0, 6.0, 8.0]})
    report = evaluate_dataframes(df, df.copy())
    assert report["overall_score"] == 100.0
    assert "categorical" in report["excluded_components"]
    assert abs(sum(report["applied_weights"].values()) - 1.0) < 1e-5


def test_evaluator_rejects_empty_or_disjoint_datasets():
    with pytest.raises(ValueError, match="non-empty"):
        evaluate_dataframes(pd.DataFrame(), pd.DataFrame({"a": [1]}))

    with pytest.raises(ValueError, match="No common columns"):
        evaluate_dataframes(pd.DataFrame({"a": [1]}), pd.DataFrame({"b": [1]}))
