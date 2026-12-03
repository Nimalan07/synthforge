import numpy as np
import pandas as pd
import pytest

from synthforge_engine.privacy import PrivacyConfig, evaluate_privacy_dataframes
from synthforge_engine.synthesis import GaussianCopulaConfig, GaussianCopulaSynthesizer


def test_privacy_detects_exact_memorization_via_nearest_neighbor():
    rng = np.random.default_rng(1)
    real_df = pd.DataFrame(
        {
            "age": rng.integers(20, 65, size=60),
            "income": rng.normal(50000, 15000, size=60),
            "dept": rng.choice(["IT", "HR", "Finance"], size=60),
        }
    )
    # Exact copy of real_df -> must flag high nearest-neighbor risk
    report = evaluate_privacy_dataframes(real_df, real_df.copy())
    nn = report["nearest_neighbor"]
    assert nn["applicable"] is True
    assert nn["exact_match_count"] == 60
    assert nn["exact_match_rate"] == 1.0
    assert nn["risk_indicator"] == "high"
    assert "do not establish differential privacy" in report["privacy_notice"].lower()


def test_privacy_mia_nn_and_attribute_inference_on_synthetic_data():
    rng = np.random.default_rng(42)
    n = 120
    age = rng.integers(22, 60, size=n)
    income = age * 1500 + rng.normal(0, 3000, size=n)
    dept = rng.choice(["IT", "HR"], size=n)
    high_risk = ((age > 45) & (income > 70000)).astype(int)

    real_df = pd.DataFrame(
        {
            "age": age,
            "income": income,
            "dept": dept,
            "high_risk": high_risk,
        }
    )
    syn_df = GaussianCopulaSynthesizer(
        GaussianCopulaConfig(random_seed=42)
    ).fit_sample(real_df, num_rows=120).synthetic_df

    report = evaluate_privacy_dataframes(
        real_df,
        syn_df,
        PrivacyConfig(
            sensitive_columns=["high_risk"],
            quasi_identifier_columns=["age", "income", "dept"],
            random_seed=42,
        ),
    )

    mia = report["membership_inference"]
    assert mia["applicable"] is True
    assert mia["sample_sizes"]["calibration_members"] > 0
    assert mia["sample_sizes"]["eval_members"] > 0
    assert 0.0 <= mia["roc_auc"] <= 1.0

    attr = report["attribute_inference"]
    assert attr["applicable"] is True
    assert attr["attributes"]["high_risk"]["applicable"] is True
    assert attr["attributes"]["high_risk"]["inference_advantage"] >= 0.0
    assert "membership_inference" in report["risk_indicators"]
    assert "nearest_neighbor" in report["risk_indicators"]
    assert "attribute_inference" in report["risk_indicators"]


def test_privacy_validation_and_empty_handling():
    with pytest.raises(ValueError, match="holdout_ratio"):
        PrivacyConfig(holdout_ratio=0.9)

    with pytest.raises(ValueError, match="non-empty"):
        evaluate_privacy_dataframes(pd.DataFrame(), pd.DataFrame({"a": [1]}))
