import numpy as np
import pandas as pd
import pytest

from synthforge_engine.synthesis import GaussianCopulaConfig, GaussianCopulaSynthesizer
from synthforge_engine.utility import (
    RepeatedUtilityConfig,
    UtilityConfig,
    evaluate_utility_dataframes,
    evaluate_utility_repeated_dataframes,
)
import synthforge_engine.utility.repeated as repeated_mod


def _make_classification_pair(n: int = 120, seed: int = 42) -> tuple[pd.DataFrame, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    age = rng.integers(20, 65, size=n)
    income = age * 1500 + rng.normal(0, 4000, size=n)
    dept = rng.choice(["IT", "HR", "Finance"], size=n)
    purchased = ((age > 38) & (income > 55000)).astype(int)
    real_df = pd.DataFrame({"age": age, "income": income, "dept": dept, "purchased": purchased})
    syn_df = (
        GaussianCopulaSynthesizer(GaussianCopulaConfig(random_seed=seed))
        .fit_sample(real_df, num_rows=n)
        .synthetic_df
    )
    return real_df, syn_df


def _make_regression_pair(n: int = 120, seed: int = 7) -> tuple[pd.DataFrame, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    x1 = rng.normal(10, 3, size=n)
    x2 = rng.normal(5, 1.5, size=n)
    y = 3.0 * x1 - 2.0 * x2 + rng.normal(0, 1.0, size=n)
    real_df = pd.DataFrame({"x1": x1, "x2": x2, "y": y})
    syn_df = (
        GaussianCopulaSynthesizer(GaussianCopulaConfig(random_seed=seed))
        .fit_sample(real_df, num_rows=n)
        .synthetic_df
    )
    return real_df, syn_df


def test_exact_v2_passthrough_for_single_split_no_seeds():
    real_df, syn_df = _make_classification_pair(100, seed=42)
    v2_rep = evaluate_utility_dataframes(
        real_df,
        syn_df,
        UtilityConfig(target_column="purchased", task_type="classification", random_seed=42),
    )
    v3_rep = evaluate_utility_repeated_dataframes(
        real_df,
        syn_df,
        RepeatedUtilityConfig(
            target_column="purchased",
            task_type="classification",
            random_seed=42,
            n_splits=1,
            seeds=None,
        ),
    )
    assert v3_rep == v2_rep
    assert "repeated_evaluation" not in v3_rep


@pytest.mark.parametrize("bad_n_splits", [0, -1, 31])
def test_invalid_n_splits_rejected(bad_n_splits):
    with pytest.raises(ValueError, match="n_splits"):
        RepeatedUtilityConfig(target_column="purchased", n_splits=bad_n_splits)


def test_empty_explicit_seeds_rejected():
    with pytest.raises(ValueError, match="empty"):
        RepeatedUtilityConfig(target_column="purchased", n_splits=1, seeds=[])


def test_duplicate_explicit_seeds_rejected():
    with pytest.raises(ValueError, match="duplicate"):
        RepeatedUtilityConfig(target_column="purchased", n_splits=3, seeds=[10, 20, 10])


def test_seed_count_mismatch_rejected():
    with pytest.raises(ValueError, match="must match n_splits"):
        RepeatedUtilityConfig(target_column="purchased", n_splits=3, seeds=[10, 20])


def test_explicit_seeds_execution_and_determinism():
    real_df, syn_df = _make_classification_pair(100, seed=11)
    cfg = RepeatedUtilityConfig(
        target_column="purchased",
        task_type="classification",
        model_family="linear",
        n_splits=3,
        seeds=[101, 205, 309],
    )
    r1 = evaluate_utility_repeated_dataframes(real_df, syn_df, cfg)
    r2 = evaluate_utility_repeated_dataframes(real_df, syn_df, cfg)

    assert r1 == r2
    rep = r1["repeated_evaluation"]
    assert rep["seeds_requested"] == [101, 205, 309]
    assert rep["seeds_succeeded"] == [101, 205, 309]
    assert [run["seed"] for run in rep["per_split_runs"]] == [101, 205, 309]


def test_classification_numerical_aggregation_and_paired_differences():
    real_df, syn_df = _make_classification_pair(120, seed=42)
    seeds = [42, 43, 44, 45]
    cfg = RepeatedUtilityConfig(
        target_column="purchased",
        task_type="classification",
        model_family="linear",
        n_splits=4,
        seeds=seeds,
    )
    res = evaluate_utility_repeated_dataframes(real_df, syn_df, cfg)
    rep = res["repeated_evaluation"]

    # Independently run v2 per seed and verify every aggregated number
    single_runs = [
        evaluate_utility_dataframes(
            real_df,
            syn_df,
            UtilityConfig(
                target_column="purchased",
                task_type="classification",
                model_family="linear",
                random_seed=s,
            ),
        )
        for s in seeds
    ]

    scores = np.array([r["utility_score"] for r in single_runs], dtype=float)
    ratios = np.array([r["tstr_to_trtr_ratio"] for r in single_runs], dtype=float)
    diffs = np.array([round(r["tstr"]["macro_f1"] - r["trtr"]["macro_f1"], 6) for r in single_runs], dtype=float)
    expected_wins = sum(1 for r in single_runs if r["tstr"]["macro_f1"] >= r["trtr"]["macro_f1"])
    expected_near_parity = sum(1 for r in single_runs if r["tstr_to_trtr_ratio"] >= 0.9)

    q75_s, q25_s = np.percentile(scores, [75, 25])
    assert rep["utility_score_stats"]["mean"] == round(float(np.mean(scores)), 2)
    assert rep["utility_score_stats"]["std"] == round(float(np.std(scores, ddof=1)), 2)
    assert rep["utility_score_stats"]["min"] == round(float(np.min(scores)), 2)
    assert rep["utility_score_stats"]["max"] == round(float(np.max(scores)), 2)
    assert rep["utility_score_stats"]["iqr"] == round(float(q75_s - q25_s), 2)

    assert rep["ratio_stats"]["mean"] == round(float(np.mean(ratios)), 4)
    assert rep["ratio_stats"]["std"] == round(float(np.std(ratios, ddof=1)), 4)

    assert rep["paired_diff_stats"]["metric"] == "macro_f1"
    assert rep["paired_diff_stats"]["mean"] == round(float(np.mean(diffs)), 6)
    assert rep["paired_diff_stats"]["std"] == round(float(np.std(diffs, ddof=1)), 6)
    assert rep["win_rate"] == round((expected_wins / 4) * 100.0, 2)
    assert rep["near_parity_rate"] == round((expected_near_parity / 4) * 100.0, 2)
    assert res["utility_score"] == rep["utility_score_stats"]["mean"]
    assert res["tstr_to_trtr_ratio"] == rep["ratio_stats"]["mean"]
    assert len(rep["statistical_limitations"]) >= 3


def test_regression_numerical_aggregation_mae_and_r2_differences():
    real_df, syn_df = _make_regression_pair(120, seed=7)
    seeds = [7, 8, 9]
    cfg = RepeatedUtilityConfig(
        target_column="y",
        task_type="regression",
        model_family="linear",
        n_splits=3,
        seeds=seeds,
    )
    res = evaluate_utility_repeated_dataframes(real_df, syn_df, cfg)
    rep = res["repeated_evaluation"]

    single_runs = [
        evaluate_utility_dataframes(
            real_df,
            syn_df,
            UtilityConfig(
                target_column="y",
                task_type="regression",
                model_family="linear",
                random_seed=s,
            ),
        )
        for s in seeds
    ]

    mae_diffs = np.array([round(r["trtr"]["mae"] - r["tstr"]["mae"], 6) for r in single_runs], dtype=float)
    r2_diffs = np.array([round(r["tstr"]["r2"] - r["trtr"]["r2"], 6) for r in single_runs], dtype=float)

    assert rep["paired_diff_stats"]["metric"] == "mae"
    assert rep["paired_diff_stats"]["mean"] == round(float(np.mean(mae_diffs)), 6)
    assert rep["paired_diff_stats"]["std"] == round(float(np.std(mae_diffs, ddof=1)), 6)
    assert rep["r2_diff_stats"]["mean"] == round(float(np.mean(r2_diffs)), 6)
    assert rep["r2_diff_stats"]["std"] == round(float(np.std(r2_diffs, ddof=1)), 6)
    assert rep["trtr_stats"]["r2"]["valid_splits"] == 3
    assert rep["tstr_stats"]["mae"]["valid_splits"] == 3


def test_win_rate_and_near_parity_rate_with_controlled_splits(monkeypatch):
    # Split 1: TSTR beats TRTR (win + near-parity)
    # Split 2: TSTR slightly trails TRTR with ratio 0.92 (not win, yes near-parity)
    # Split 3: TSTR trails TRTR with ratio 0.70 (neither)
    canned = {
        1: {
            "target_column": "y",
            "task_type": "classification",
            "model_family": "linear",
            "feature_columns": ["x"],
            "real_train_rows": 80,
            "real_test_rows": 20,
            "synthetic_train_rows": 80,
            "primary_metric": "macro_f1",
            "tstr_to_trtr_ratio": 1.05,
            "utility_score": 100.0,
            "trtr": {"macro_f1": 0.80, "f1": 0.80, "accuracy": 0.80, "roc_auc": 0.85},
            "tstr": {"macro_f1": 0.84, "f1": 0.84, "accuracy": 0.84, "roc_auc": 0.88},
            "privacy_notice": "notice",
            "reliability_warning": None,
            "class_balance_summary": {"missing_synthetic_classes": []},
        },
        2: {
            "target_column": "y",
            "task_type": "classification",
            "model_family": "linear",
            "feature_columns": ["x"],
            "real_train_rows": 80,
            "real_test_rows": 20,
            "synthetic_train_rows": 80,
            "primary_metric": "macro_f1",
            "tstr_to_trtr_ratio": 0.92,
            "utility_score": 92.0,
            "trtr": {"macro_f1": 0.80, "f1": 0.80, "accuracy": 0.80, "roc_auc": 0.85},
            "tstr": {"macro_f1": 0.736, "f1": 0.74, "accuracy": 0.74, "roc_auc": 0.80},
            "privacy_notice": "notice",
            "reliability_warning": None,
            "class_balance_summary": {"missing_synthetic_classes": []},
        },
        3: {
            "target_column": "y",
            "task_type": "classification",
            "model_family": "linear",
            "feature_columns": ["x"],
            "real_train_rows": 80,
            "real_test_rows": 20,
            "synthetic_train_rows": 80,
            "primary_metric": "macro_f1",
            "tstr_to_trtr_ratio": 0.70,
            "utility_score": 70.0,
            "trtr": {"macro_f1": 0.80, "f1": 0.80, "accuracy": 0.80, "roc_auc": 0.85},
            "tstr": {"macro_f1": 0.56, "f1": 0.58, "accuracy": 0.58, "roc_auc": 0.65},
            "privacy_notice": "notice",
            "reliability_warning": None,
            "class_balance_summary": {"missing_synthetic_classes": []},
        },
    }

    monkeypatch.setattr(
        repeated_mod,
        "evaluate_utility_dataframes",
        lambda real_df, syn_df, cfg: canned[cfg.random_seed],
    )
    dummy = pd.DataFrame({"x": [1, 2], "y": [0, 1]})
    res = evaluate_utility_repeated_dataframes(
        dummy,
        dummy,
        RepeatedUtilityConfig(target_column="y", n_splits=3, seeds=[1, 2, 3]),
    )
    rep = res["repeated_evaluation"]
    assert rep["win_rate"] == round((1 / 3) * 100.0, 2)
    assert rep["near_parity_rate"] == round((2 / 3) * 100.0, 2)
    assert rep["stability_label"] == "unstable"  # std([100, 92, 70]) = 15.53 > 15


def test_single_successful_split_and_partial_failures(monkeypatch):
    real_df, syn_df = _make_classification_pair(100, seed=55)
    orig_eval = evaluate_utility_dataframes

    def flaky_eval(r_df, s_df, cfg):
        if cfg.random_seed in (1, 2):
            raise ValueError(f"Split failed on seed {cfg.random_seed}")
        return orig_eval(r_df, s_df, cfg)

    monkeypatch.setattr(repeated_mod, "evaluate_utility_dataframes", flaky_eval)

    # 1 successful split, 2 failed
    res_one = evaluate_utility_repeated_dataframes(
        real_df,
        syn_df,
        RepeatedUtilityConfig(target_column="purchased", n_splits=3, seeds=[1, 2, 3]),
    )
    rep_one = res_one["repeated_evaluation"]
    assert rep_one["n_splits_requested"] == 3
    assert rep_one["n_splits_succeeded"] == 1
    assert rep_one["n_splits_failed"] == 2
    assert rep_one["utility_score_stats"]["std"] is None
    assert rep_one["stability_label"] == "insufficient_splits"
    assert rep_one["failed_splits"] == [
        {"seed": 1, "error": "Split failed on seed 1"},
        {"seed": 2, "error": "Split failed on seed 2"},
    ]
    assert "std=null" in (res_one["reliability_warning"] or "")
    assert "2 of 3" in (res_one["reliability_warning"] or "")

    # 2 successful splits, 1 failed -> sample std available
    res_two = evaluate_utility_repeated_dataframes(
        real_df,
        syn_df,
        RepeatedUtilityConfig(target_column="purchased", n_splits=3, seeds=[1, 3, 4]),
    )
    rep_two = res_two["repeated_evaluation"]
    assert rep_two["n_splits_succeeded"] == 2
    assert rep_two["n_splits_failed"] == 1
    assert isinstance(rep_two["utility_score_stats"]["std"], float)
    assert rep_two["stability_label"] != "insufficient_splits"


def test_all_splits_failing_raises_value_error(monkeypatch):
    def always_fail(r_df, s_df, cfg):
        raise ValueError(f"bad split {cfg.random_seed}")

    monkeypatch.setattr(repeated_mod, "evaluate_utility_dataframes", always_fail)
    dummy = pd.DataFrame({"x": [1, 2], "y": [0, 1]})
    with pytest.raises(ValueError, match="All 3 utility evaluation splits failed"):
        evaluate_utility_repeated_dataframes(
            dummy,
            dummy,
            RepeatedUtilityConfig(target_column="y", n_splits=3, seeds=[10, 20, 30]),
        )


def test_missing_synthetic_classes_aggregated_across_splits():
    rng = np.random.default_rng(99)
    n = 100
    real_df = pd.DataFrame({"x1": rng.normal(0, 1, size=n), "target": [0] * 90 + [1] * 10})
    syn_df = pd.DataFrame({"x1": rng.normal(0, 1, size=n), "target": [0] * n})

    res = evaluate_utility_repeated_dataframes(
        real_df,
        syn_df,
        RepeatedUtilityConfig(target_column="target", task_type="classification", n_splits=3),
    )
    rep = res["repeated_evaluation"]
    assert rep["missing_synthetic_classes_union"] == ["1"]
    assert rep["splits_with_missing_classes"] == 3
    assert "missing real test classes" in (res["reliability_warning"] or "").lower()
    assert len(rep["statistical_limitations"]) >= 3


def test_single_split_with_explicit_seed_and_no_dataframe_mutation():
    real_df, syn_df = _make_classification_pair(80, seed=61)
    real_copy = real_df.copy(deep=True)
    syn_copy = syn_df.copy(deep=True)

    res = evaluate_utility_repeated_dataframes(
        real_df,
        syn_df,
        RepeatedUtilityConfig(
            target_column="purchased",
            task_type="classification",
            n_splits=1,
            seeds=[42],
        ),
    )
    rep = res["repeated_evaluation"]
    assert rep["n_splits_requested"] == 1
    assert rep["n_splits_succeeded"] == 1
    assert rep["seeds_requested"] == [42]
    assert rep["utility_score_stats"]["std"] is None
    assert rep["stability_label"] == "insufficient_splits"
    pd.testing.assert_frame_equal(real_df, real_copy)
    pd.testing.assert_frame_equal(syn_df, syn_copy)
