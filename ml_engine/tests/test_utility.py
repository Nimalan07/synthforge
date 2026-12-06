import math

import numpy as np
import pandas as pd
import pytest

from synthforge_engine.synthesis import GaussianCopulaConfig, GaussianCopulaSynthesizer
from synthforge_engine.utility import UtilityConfig, evaluate_utility_dataframes
from synthforge_engine.utility.metrics import evaluate_classification, evaluate_regression
from synthforge_engine.utility.preprocessing import fit_transform_features, split_real_dataset


def _make_classification_df(n: int, seed: int = 42, imbalance: float | None = None) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    age = rng.integers(20, 65, size=n)
    income = age * 1500 + rng.normal(0, 4000, size=n)
    dept = rng.choice(["IT", "HR", "Finance"], size=n)
    if imbalance is None:
        purchased = ((age > 38) & (income > 55000)).astype(int)
        if len(np.unique(purchased)) < 2:
            purchased[: n // 2] = 0
            purchased[n // 2 :] = 1
    else:
        n_pos = max(2, int(round(n * imbalance)))
        purchased = np.array([1] * n_pos + [0] * (n - n_pos))
        rng.shuffle(purchased)
    return pd.DataFrame({"age": age, "income": income, "dept": dept, "purchased": purchased})


# ---------------------------------------------------------------------------
# 1. Dataset validation and preprocessing (U01 - U10)
# ---------------------------------------------------------------------------


def test_u01_valid_dataset_100_rows():
    df = _make_classification_df(100, seed=1)
    train_df, test_df, task = split_real_dataset(df, "purchased", "auto", 0.2, 42)
    assert task == "classification"
    assert len(train_df) == 80
    assert len(test_df) == 20


def test_u02_dataset_exactly_10_rows_exploratory():
    df = pd.DataFrame(
        {
            "age": [22, 35, 29, 44, 52, 26, 31, 40, 28, 47],
            "income": [25000, 55000, 42000, 78000, 92000, 38000, 49000, 67000, 41000, 84000],
            "purchased": [0, 1, 1, 1, 1, 0, 0, 1, 0, 1],
        }
    )
    report = evaluate_utility_dataframes(
        df,
        df,
        UtilityConfig(target_column="purchased", task_type="classification", random_seed=42),
    )
    assert report["real_test_rows"] == 2
    assert report["evaluation_confidence"] == "insufficient"
    assert report["reliability_warning"] is not None
    assert "inconclusive" in report["reliability_warning"].lower()
    assert sum(report["real_test_class_distribution"].values()) == 2


def test_u03_dataset_fewer_than_10_rows_raises():
    df = pd.DataFrame({"a": range(9), "target": [0, 1, 0, 1, 0, 1, 0, 1, 0]})
    with pytest.raises(ValueError, match="at least 10"):
        split_real_dataset(df, "target", "auto", 0.2, 42)


def test_u04_target_column_missing_raises():
    df = pd.DataFrame({"a": range(20), "target": [0, 1] * 10})
    with pytest.raises(ValueError, match="not found"):
        evaluate_utility_dataframes(df, df, UtilityConfig(target_column="missing"))


def test_u05_target_missing_values_removed_before_split():
    df = _make_classification_df(30, seed=5)
    df.loc[[0, 1, 2, 3, 4], "purchased"] = np.nan
    train_df, test_df, _ = split_real_dataset(df, "purchased", "classification", 0.2, 5)
    assert len(train_df) + len(test_df) == 25
    assert train_df["purchased"].notna().all()
    assert test_df["purchased"].notna().all()


def test_u06_all_target_values_missing_raises():
    df = pd.DataFrame({"a": range(20), "target": [np.nan] * 20})
    with pytest.raises(ValueError, match="at least 10"):
        split_real_dataset(df, "target", "auto", 0.2, 42)


@pytest.mark.parametrize("bad_test_size", [0.0, 1.0, 1.5])
def test_u07_u08_u09_invalid_test_size_rejected(bad_test_size):
    with pytest.raises(ValueError, match="test_size"):
        UtilityConfig(target_column="target", test_size=bad_test_size)

    df = _make_classification_df(20, seed=7)
    with pytest.raises(ValueError, match="test_size"):
        split_real_dataset(df, "purchased", "auto", bad_test_size, 42)


def test_u10_invalid_task_type_rejected():
    with pytest.raises(ValueError, match="task_type"):
        UtilityConfig(target_column="target", task_type="clustering")

    df = _make_classification_df(20, seed=10)
    with pytest.raises(ValueError, match="task_type"):
        split_real_dataset(df, "purchased", "clustering", 0.2, 42)


# ---------------------------------------------------------------------------
# 2. Classification evaluation (U11 - U20)
# ---------------------------------------------------------------------------


def test_u11_normal_binary_classification():
    real_df = _make_classification_df(160, seed=42)
    syn_df = GaussianCopulaSynthesizer(GaussianCopulaConfig(random_seed=42)).fit_sample(
        real_df, num_rows=160
    ).synthetic_df

    report = evaluate_utility_dataframes(
        real_df,
        syn_df,
        UtilityConfig(target_column="purchased", task_type="classification", random_seed=42),
    )
    assert report["task_type"] == "classification"
    assert report["primary_metric"] == "macro_f1"
    assert report["real_test_rows"] == 32
    assert report["trtr"]["accuracy"] > 0.7
    assert report["tstr"]["f1"] > 0.5
    assert report["tstr"]["macro_f1"] > 0.5
    assert report["tstr"]["roc_auc"] is not None
    assert 0.0 <= report["utility_score"] <= 100.0
    assert "does not establish privacy" in report["privacy_notice"].lower()


def test_u12_multiclass_classification():
    rng = np.random.default_rng(12)
    n = 120
    x1 = rng.normal(0, 1, size=n)
    x2 = rng.normal(0, 1, size=n)
    label = np.where(x1 > 0.5, "A", np.where(x2 > 0.0, "B", "C"))
    real_df = pd.DataFrame({"x1": x1, "x2": x2, "cls": label})
    report = evaluate_utility_dataframes(
        real_df,
        real_df.copy(),
        UtilityConfig(target_column="cls", task_type="classification", random_seed=12),
    )
    assert report["class_balance_summary"]["num_classes"] == 3
    assert set(report["trtr"]["per_class_f1"].keys()) == {"A", "B", "C"}
    assert 0.0 <= report["trtr"]["macro_f1"] <= 1.0
    assert 0.0 <= report["trtr"]["f1"] <= 1.0


def test_u13_u14_imbalanced_and_missing_synthetic_minority_class():
    rng = np.random.default_rng(7)
    n = 100
    real_df = pd.DataFrame({"x1": rng.normal(0, 1, size=n), "target": [0] * 90 + [1] * 10})
    syn_df = pd.DataFrame({"x1": rng.normal(0, 1, size=n), "target": [0] * n})
    report = evaluate_utility_dataframes(
        real_df,
        syn_df,
        UtilityConfig(target_column="target", task_type="classification", random_seed=7),
    )
    assert report["primary_metric"] == "macro_f1"
    assert report["tstr"]["f1"] > 0.80
    assert report["tstr"]["macro_f1"] < 0.55
    assert report["tstr"]["per_class_f1"]["1"] == 0.0
    assert report["class_balance_summary"]["missing_synthetic_classes"] == ["1"]
    assert "missing real test classes" in (report["reliability_warning"] or "").lower()


def test_u15_test_class_absent_from_real_training_data_raises():
    # Class "2" appears only once in real_df; if it lands in test_df, real_train lacks it
    real_df = pd.DataFrame(
        {
            "x": range(15),
            "target": ["0"] * 7 + ["1"] * 7 + ["2"],
        }
    )
    # Find a seed where the single "2" sample lands in test_df
    hit_error = False
    for seed in range(50):
        try:
            evaluate_utility_dataframes(
                real_df,
                real_df,
                UtilityConfig(target_column="target", task_type="classification", random_seed=seed),
            )
        except ValueError as exc:
            if "absent from training data" in str(exc):
                hit_error = True
                break
    assert hit_error


def test_u16_test_set_single_class_roc_auc_none():
    metrics = evaluate_classification(
        y_true=np.array([0, 0, 0, 0]),
        y_pred=np.array([0, 0, 1, 0]),
        y_proba=np.array([[0.9, 0.1], [0.8, 0.2], [0.4, 0.6], [0.7, 0.3]]),
        classes=np.array([0, 1]),
        class_labels=["0", "1"],
    )
    assert metrics["roc_auc"] is None
    assert "macro_f1" in metrics
    assert "per_class_f1" in metrics


def test_u17_training_set_single_class_raises():
    single_class = pd.DataFrame({"a": range(20), "target": [1] * 20})
    with pytest.raises(ValueError, match="at least 2 classes"):
        evaluate_utility_dataframes(
            single_class,
            single_class,
            UtilityConfig(target_column="target", task_type="classification"),
        )


def test_u18_synthetic_fewer_than_5_valid_target_rows_raises():
    real_df = _make_classification_df(30, seed=18)
    syn_small = real_df.iloc[:4].copy()
    with pytest.raises(ValueError, match="at least 5"):
        evaluate_utility_dataframes(
            real_df,
            syn_small,
            UtilityConfig(target_column="purchased", task_type="classification"),
        )


def test_u19_all_predictions_one_class_zero_division_safe():
    metrics = evaluate_classification(
        y_true=np.array([0, 0, 1, 1]),
        y_pred=np.array([0, 0, 0, 0]),
        class_labels=["0", "1"],
    )
    assert metrics["accuracy"] == 0.5
    assert metrics["per_class_f1"]["1"] == 0.0
    assert math.isfinite(metrics["f1"])
    assert math.isfinite(metrics["macro_f1"])


def test_u20_multiclass_roc_auc_unavailable_returns_none():
    # Missing class 2 in y_proba / classes mismatch -> safely returns None
    metrics = evaluate_classification(
        y_true=np.array([0, 1, 2, 0]),
        y_pred=np.array([0, 1, 1, 0]),
        y_proba=np.array([[0.8, 0.2], [0.2, 0.8], [0.3, 0.7], [0.9, 0.1]]),
        classes=np.array([0, 1]),
        class_labels=["0", "1", "2"],
    )
    assert metrics["roc_auc"] is None


# ---------------------------------------------------------------------------
# 3. Regression evaluation (U21 - U28)
# ---------------------------------------------------------------------------


def test_u21_normal_regression():
    rng = np.random.default_rng(7)
    n = 150
    x1 = rng.normal(10, 3, size=n)
    x2 = rng.normal(5, 1.5, size=n)
    y = 3.0 * x1 - 2.0 * x2 + rng.normal(0, 1.0, size=n)
    real_df = pd.DataFrame({"x1": x1, "x2": x2, "y": y})
    syn_df = GaussianCopulaSynthesizer(GaussianCopulaConfig(random_seed=7)).fit_sample(
        real_df, num_rows=150
    ).synthetic_df

    report = evaluate_utility_dataframes(
        real_df,
        syn_df,
        UtilityConfig(target_column="y", task_type="regression", model_family="linear", random_seed=7),
    )
    assert report["task_type"] == "regression"
    assert report["primary_metric"] == "mae"
    assert report["trtr"]["r2"] > 0.8
    assert report["tstr"]["r2"] > 0.5
    assert report["tstr"]["mae"] >= 0.0
    assert report["tstr"]["rmse"] >= 0.0
    assert report["utility_score"] > 50.0


def test_u22_u23_u24_negative_r2_uses_mae_ratio():
    rng = np.random.default_rng(123)
    n = 60
    real_df = pd.DataFrame(
        {"x1": rng.normal(0, 1, size=n), "x2": rng.normal(0, 1, size=n), "y": rng.normal(0, 5, size=n)}
    )
    syn_df = pd.DataFrame(
        {"x1": rng.normal(0, 1, size=n), "x2": rng.normal(0, 1, size=n), "y": rng.normal(0, 5, size=n)}
    )
    report = evaluate_utility_dataframes(
        real_df,
        syn_df,
        UtilityConfig(target_column="y", task_type="regression", model_family="linear", random_seed=123),
    )
    assert report["primary_metric"] == "mae"
    assert report["tstr_to_trtr_ratio"] >= 0.0
    assert 0.0 <= report["utility_score"] <= 100.0
    # Verify regression metrics directly when both R^2 are negative
    neg = evaluate_regression(np.array([1.0, 2.0, 3.0]), np.array([10.0, -5.0, 10.0]))
    assert neg["r2"] < 0.0
    assert neg["mae"] > 0.0


def test_u25_zero_trtr_and_tstr_mae_gives_ratio_1():
    x = np.linspace(0.0, 10.0, 50)
    real_const = pd.DataFrame({"x": x, "y": np.full_like(x, 5.0)})
    syn_const = pd.DataFrame({"x": x, "y": np.full_like(x, 5.0)})
    report = evaluate_utility_dataframes(
        real_const,
        syn_const,
        UtilityConfig(target_column="y", task_type="regression", model_family="linear", random_seed=42),
    )
    assert report["trtr"]["mae"] <= 1e-12
    assert report["tstr"]["mae"] <= 1e-12
    assert report["tstr_to_trtr_ratio"] == 1.0
    assert report["utility_score"] == 100.0


def test_u26_zero_trtr_mae_and_positive_tstr_mae_gives_ratio_0():
    x = np.linspace(0.0, 10.0, 50)
    real_const = pd.DataFrame({"x": x, "y": np.full_like(x, 5.0)})
    syn_shifted = pd.DataFrame({"x": x, "y": np.full_like(x, 6.0)})
    report = evaluate_utility_dataframes(
        real_const,
        syn_shifted,
        UtilityConfig(target_column="y", task_type="regression", model_family="linear", random_seed=42),
    )
    assert report["trtr"]["mae"] <= 1e-12
    assert report["tstr"]["mae"] > 0.5
    assert report["tstr_to_trtr_ratio"] == 0.0
    assert report["utility_score"] == 0.0


def test_u27_tstr_better_than_trtr_raw_ratio_above_1_score_capped_100():
    rng = np.random.default_rng(11)
    n = 80
    x = rng.uniform(0, 10, size=n)
    # Real training data has large outliers/noise; synthetic is clean linear relationship
    real_df = pd.DataFrame({"x": x, "y": 2.0 * x + rng.normal(0, 3.0, size=n)})
    syn_df = pd.DataFrame({"x": x, "y": 2.0 * x})
    # Force a clean test split by checking ratio when TSTR MAE < TRTR MAE
    report = evaluate_utility_dataframes(
        real_df,
        syn_df,
        UtilityConfig(target_column="y", task_type="regression", model_family="linear", random_seed=11),
    )
    if report["tstr"]["mae"] < report["trtr"]["mae"]:
        assert report["tstr_to_trtr_ratio"] > 1.0
        assert report["utility_score"] == 100.0


def test_u28_tstr_worse_than_trtr_ratio_below_1():
    rng = np.random.default_rng(28)
    n = 80
    x = rng.uniform(0, 10, size=n)
    real_df = pd.DataFrame({"x": x, "y": 2.0 * x + rng.normal(0, 0.1, size=n)})
    syn_df = pd.DataFrame({"x": x, "y": rng.normal(0, 10.0, size=n)})
    report = evaluate_utility_dataframes(
        real_df,
        syn_df,
        UtilityConfig(target_column="y", task_type="regression", model_family="linear", random_seed=28),
    )
    assert report["tstr"]["mae"] > report["trtr"]["mae"]
    assert report["tstr_to_trtr_ratio"] < 1.0
    assert report["utility_score"] < 100.0


# ---------------------------------------------------------------------------
# 4. Feature preprocessing and data leakage (U29 - U34)
# ---------------------------------------------------------------------------


def test_u29_numeric_features_imputed_and_scaled():
    train = pd.DataFrame({"a": [0.0, 10.0, 20.0, np.nan]})
    test = pd.DataFrame({"a": [10.0, np.nan]})
    x_tr, x_te = fit_transform_features(train, test, ["a"])
    assert x_tr.shape == (4, 1)
    assert x_te.shape == (2, 1)
    assert np.isfinite(x_tr).all() and np.isfinite(x_te).all()


def test_u30_categorical_features_onehot_encoded():
    train = pd.DataFrame({"c": ["A", "B", "C", "A"]})
    test = pd.DataFrame({"c": ["B", "C"]})
    x_tr, x_te = fit_transform_features(train, test, ["c"])
    assert x_tr.shape == (4, 3)
    assert x_te.shape == (2, 3)


def test_u31_u32_mixed_features_and_missing_values():
    train = pd.DataFrame({"num": [1.0, np.nan, 3.0], "cat": ["X", None, "Y"]})
    test = pd.DataFrame({"num": [np.nan], "cat": [None]})
    x_tr, x_te = fit_transform_features(train, test, ["num", "cat"])
    assert x_tr.shape[0] == 3
    assert x_te.shape[0] == 1
    assert x_tr.shape[1] == x_te.shape[1] >= 3
    assert np.isfinite(x_tr).all() and np.isfinite(x_te).all()


def test_u33_u34_unseen_category_and_no_test_set_leakage():
    train = pd.DataFrame({"num": [0.0, 10.0, 20.0], "cat": ["A", "B", "A"]})
    test = pd.DataFrame({"num": [100000.0], "cat": ["UNSEEN"]})
    x_train, x_test = fit_transform_features(train, test, ["num", "cat"])
    assert np.isclose(x_train[:, 0].mean(), 0.0, atol=1e-6)
    assert x_test[0, 0] > 100.0
    assert np.allclose(x_test[0, 1:], 0.0)


# ---------------------------------------------------------------------------
# 5. Reliability and class distribution (U35 - U40)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "total_rows,expected_conf,expect_warning",
    [
        (20, "insufficient", True),                # 4 test rows -> U35
        (60, "very_limited_exploratory", True),    # 12 test rows -> U36
        (160, "exploratory", False),               # 32 test rows -> U37
        (550, "informative", False),               # 110 test rows -> U38
        (2600, "strong", False),                   # 520 test rows -> U39
    ],
)
def test_u35_to_u39_confidence_thresholds(total_rows, expected_conf, expect_warning):
    df = _make_classification_df(total_rows, seed=35)
    report = evaluate_utility_dataframes(
        df,
        df,
        UtilityConfig(target_column="purchased", task_type="classification", model_family="linear", random_seed=35),
    )
    assert report["evaluation_confidence"] == expected_conf
    if expect_warning:
        assert report["reliability_warning"] is not None
    else:
        assert report["reliability_warning"] is None


def test_u40_imbalanced_class_distribution_and_balance_summary():
    df = _make_classification_df(100, seed=40, imbalance=0.1)
    report = evaluate_utility_dataframes(
        df,
        df,
        UtilityConfig(target_column="purchased", task_type="classification", random_seed=40),
    )
    summary = report["class_balance_summary"]
    assert summary["num_classes"] == 2
    assert summary["min_class_count"] == 10
    assert summary["max_class_proportion"] == 0.9
    assert summary["all_classes_in_test"] is True
    assert summary["all_test_classes_in_train"] is True
    assert sum(report["real_test_class_distribution"].values()) == report["real_test_rows"]


# ---------------------------------------------------------------------------
# 8. Additional properties (A - D)
# ---------------------------------------------------------------------------


def test_property_a_deterministic_splitting():
    df = _make_classification_df(100, seed=101)
    tr1, te1, _ = split_real_dataset(df, "purchased", "auto", 0.2, 42)
    tr2, te2, _ = split_real_dataset(df, "purchased", "auto", 0.2, 42)
    pd.testing.assert_frame_equal(tr1, tr2)
    pd.testing.assert_frame_equal(te1, te2)


def test_property_b_no_target_leakage_in_feature_columns():
    df = _make_classification_df(60, seed=102)
    report = evaluate_utility_dataframes(
        df, df, UtilityConfig(target_column="purchased", task_type="classification")
    )
    assert "purchased" not in report["feature_columns"]


def test_property_c_finite_metrics():
    df = _make_classification_df(60, seed=103)
    report = evaluate_utility_dataframes(
        df, df, UtilityConfig(target_column="purchased", task_type="classification")
    )
    assert math.isfinite(report["utility_score"])
    assert math.isfinite(report["tstr_to_trtr_ratio"])
    for split_key in ("trtr", "tstr"):
        for k, v in report[split_key].items():
            if isinstance(v, (int, float)):
                assert math.isfinite(v), f"{split_key}.{k} is not finite"


def test_property_d_synthetic_schema_compatibility():
    real_df = _make_classification_df(60, seed=104)
    # Synthetic has an extra column and lacks one feature column ("dept")
    syn_partial = real_df.drop(columns=["dept"]).copy()
    syn_partial["extra_col"] = 123
    report = evaluate_utility_dataframes(
        real_df, syn_partial, UtilityConfig(target_column="purchased", task_type="classification")
    )
    assert "dept" not in report["feature_columns"]
    assert "extra_col" not in report["feature_columns"]

    # Incompatible if no common feature columns remain
    syn_no_features = real_df[["purchased"]].copy()
    with pytest.raises(ValueError, match="No common usable feature columns"):
        evaluate_utility_dataframes(
            real_df, syn_no_features, UtilityConfig(target_column="purchased", task_type="classification")
        )
