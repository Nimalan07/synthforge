from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from synthforge_engine.ingestion.loader import load_dataset
from synthforge_engine.utility.evaluator import evaluate_utility_dataframes
from synthforge_engine.utility.schemas import UtilityConfig

MAX_SPLITS = 30

STATISTICAL_LIMITATIONS = [
    (
        "Repeated holdout splits share overlapping training and test observations "
        "and are therefore correlated rather than independent samples."
    ),
    (
        "Repeated splits over a single fixed synthetic dataset measure sensitivity "
        "to real-data partitioning, not variability across synthetic generation seeds."
    ),
    (
        "Descriptive standard deviation and stability labels summarize split-to-split "
        "dispersion and are not formal population-level statistical guarantees."
    ),
]

STABILITY_METHODOLOGY = (
    "Project-defined heuristics on utility_score sample standard deviation (ddof=1): "
    "stable (<= 5.0), moderate_variance (> 5.0 and <= 15.0), unstable (> 15.0), "
    "or insufficient_splits (< 2 successful splits). Not a universal statistical standard."
)


@dataclass
class RepeatedUtilityConfig:
    """Configuration for repeated holdout TRTR/TSTR utility evaluation."""

    target_column: str
    task_type: str = "auto"
    test_size: float = 0.2
    random_seed: int = 42
    model_family: str = "random_forest"
    n_splits: int = 1
    seeds: list[int] | None = None

    def __post_init__(self) -> None:
        # Validate base v2 config fields consistently
        UtilityConfig(
            target_column=self.target_column,
            task_type=self.task_type,
            test_size=self.test_size,
            random_seed=self.random_seed,
            model_family=self.model_family,
        )
        self.target_column = self.target_column.strip()
        self.task_type = self.task_type.lower()
        self.model_family = self.model_family.lower()

        if self.n_splits < 1 or self.n_splits > MAX_SPLITS:
            raise ValueError(f"n_splits must be between 1 and {MAX_SPLITS}")

        if self.seeds is not None:
            if len(self.seeds) == 0:
                raise ValueError("seeds cannot be empty when provided")
            if len(self.seeds) != self.n_splits:
                raise ValueError(
                    f"Length of seeds ({len(self.seeds)}) must match n_splits ({self.n_splits})"
                )
            if len(set(self.seeds)) != len(self.seeds):
                raise ValueError("seeds must not contain duplicate values")
            self.seeds = [int(s) for s in self.seeds]

    def resolve_seeds(self) -> list[int]:
        """Return explicit seeds or generate deterministic seeds from random_seed."""
        if self.seeds is not None:
            return list(self.seeds)
        return [self.random_seed + i for i in range(self.n_splits)]


def _summarize_values(values: list[float], round_digits: int = 4) -> dict[str, Any]:
    """Compute descriptive statistics for a non-empty list of finite floats."""
    arr = np.asarray(values, dtype=float)
    q75, q25 = np.percentile(arr, [75, 25])
    std_val = round(float(np.std(arr, ddof=1)), round_digits) if len(arr) >= 2 else None
    return {
        "mean": round(float(np.mean(arr)), round_digits),
        "std": std_val,
        "min": round(float(np.min(arr)), round_digits),
        "max": round(float(np.max(arr)), round_digits),
        "iqr": round(float(q75 - q25), round_digits),
        "valid_splits": int(len(arr)),
    }


def _aggregate_metric_dict(split_dicts: list[dict[str, Any]]) -> tuple[dict[str, float | None], dict[str, dict[str, Any]]]:
    """Aggregate scalar numeric metrics across splits into means and full stats."""
    means: dict[str, float | None] = {}
    stats: dict[str, dict[str, Any]] = {}
    if not split_dicts:
        return means, stats

    keys = [k for k, v in split_dicts[0].items() if not isinstance(v, dict)]
    for key in keys:
        vals = [float(d[key]) for d in split_dicts if d.get(key) is not None]
        if vals:
            summary = _summarize_values(vals, round_digits=6)
            means[key] = summary["mean"]
            stats[key] = summary
        else:
            means[key] = None
    return means, stats


def _classify_stability(std_utility: float | None, succeeded: int) -> str:
    if succeeded < 2 or std_utility is None:
        return "insufficient_splits"
    if std_utility <= 5.0:
        return "stable"
    if std_utility <= 15.0:
        return "moderate_variance"
    return "unstable"


def evaluate_utility_repeated_dataframes(
    real_df: pd.DataFrame,
    synthetic_df: pd.DataFrame,
    config: RepeatedUtilityConfig,
) -> dict[str, Any]:
    """Run repeated holdout TRTR/TSTR evaluation across multiple random seeds.

    When n_splits == 1 and no explicit seed list is supplied, returns the exact v2
    single-split payload unchanged.
    """
    if config.n_splits == 1 and config.seeds is None:
        return evaluate_utility_dataframes(
            real_df=real_df,
            synthetic_df=synthetic_df,
            config=UtilityConfig(
                target_column=config.target_column,
                task_type=config.task_type,
                test_size=config.test_size,
                random_seed=config.random_seed,
                model_family=config.model_family,
            ),
        )

    seeds_to_run = config.resolve_seeds()
    split_reports: list[tuple[int, dict[str, Any]]] = []
    failed_splits: list[dict[str, Any]] = []

    for seed in seeds_to_run:
        split_cfg = UtilityConfig(
            target_column=config.target_column,
            task_type=config.task_type,
            test_size=config.test_size,
            random_seed=seed,
            model_family=config.model_family,
        )
        try:
            rep = evaluate_utility_dataframes(real_df, synthetic_df, split_cfg)
            split_reports.append((seed, rep))
        except Exception as exc:
            failed_splits.append({"seed": seed, "error": str(exc)})

    if not split_reports:
        reasons = "; ".join(f"seed={f['seed']}: {f['error']}" for f in failed_splits)
        raise ValueError(f"All {len(seeds_to_run)} utility evaluation splits failed: {reasons}")

    first_rep = split_reports[0][1]
    resolved_task = first_rep["task_type"]
    succeeded_count = len(split_reports)

    utility_scores = [float(r["utility_score"]) for _, r in split_reports]
    ratios = [float(r["tstr_to_trtr_ratio"]) for _, r in split_reports]
    utility_score_stats = _summarize_values(utility_scores, round_digits=2)
    ratio_stats = _summarize_values(ratios, round_digits=4)

    trtr_means, trtr_stats = _aggregate_metric_dict([r["trtr"] for _, r in split_reports])
    tstr_means, tstr_stats = _aggregate_metric_dict([r["tstr"] for _, r in split_reports])

    paired_diffs: list[float] = []
    r2_diffs: list[float] = []
    wins = 0
    near_parity = 0
    per_split_runs: list[dict[str, Any]] = []
    missing_classes_union: set[str] = set()
    splits_with_missing_classes = 0

    for seed, rep in split_reports:
        if resolved_task == "classification":
            trtr_val = float(rep["trtr"]["macro_f1"])
            tstr_val = float(rep["tstr"]["macro_f1"])
            paired_diff = round(tstr_val - trtr_val, 6)
            is_win = tstr_val >= trtr_val
            diff_metric = "macro_f1"
        else:
            trtr_val = float(rep["trtr"]["mae"])
            tstr_val = float(rep["tstr"]["mae"])
            # Positive paired_diff means TSTR achieved lower MAE than TRTR
            paired_diff = round(trtr_val - tstr_val, 6)
            is_win = tstr_val <= trtr_val
            diff_metric = "mae"
            r2_diffs.append(round(float(rep["tstr"]["r2"]) - float(rep["trtr"]["r2"]), 6))

        paired_diffs.append(paired_diff)
        if is_win:
            wins += 1
        if float(rep["tstr_to_trtr_ratio"]) >= 0.9:
            near_parity += 1

        cls_summary = rep.get("class_balance_summary") or {}
        missing_cls = cls_summary.get("missing_synthetic_classes") or []
        if missing_cls:
            splits_with_missing_classes += 1
            missing_classes_union.update(missing_cls)

        per_split_runs.append(
            {
                "seed": seed,
                "trtr_primary": trtr_val,
                "tstr_primary": tstr_val,
                "paired_diff": paired_diff,
                "tstr_to_trtr_ratio": rep["tstr_to_trtr_ratio"],
                "utility_score": rep["utility_score"],
                "real_test_rows": rep["real_test_rows"],
                "trtr": rep["trtr"],
                "tstr": rep["tstr"],
                "missing_synthetic_classes": missing_cls,
            }
        )

    paired_diff_stats = _summarize_values(paired_diffs, round_digits=6)
    paired_diff_stats["metric"] = diff_metric
    paired_diff_stats["definition"] = (
        "tstr_macro_f1 - trtr_macro_f1 (positive = TSTR better)"
        if resolved_task == "classification"
        else "trtr_mae - tstr_mae (positive = TSTR lower error)"
    )

    r2_diff_stats = (
        _summarize_values(r2_diffs, round_digits=6) if resolved_task == "regression" else None
    )

    stability_label = _classify_stability(utility_score_stats["std"], succeeded_count)

    warnings: list[str] = []
    if first_rep.get("reliability_warning"):
        warnings.append(str(first_rep["reliability_warning"]))
    if succeeded_count < 2:
        warnings.append(
            "Only 1 split succeeded; descriptive standard deviation is unavailable (std=null)."
        )
    if failed_splits:
        warnings.append(
            f"{len(failed_splits)} of {len(seeds_to_run)} requested splits failed and were excluded from aggregation."
        )
    combined_warning = " ".join(warnings) if warnings else None

    repeated_payload: dict[str, Any] = {
        "n_splits_requested": len(seeds_to_run),
        "n_splits_succeeded": succeeded_count,
        "n_splits_failed": len(failed_splits),
        "seeds_requested": seeds_to_run,
        "seeds_succeeded": [s for s, _ in split_reports],
        "stability_label": stability_label,
        "stability_methodology": STABILITY_METHODOLOGY,
        "win_rate": round((wins / succeeded_count) * 100.0, 2),
        "near_parity_rate": round((near_parity / succeeded_count) * 100.0, 2),
        "utility_score_stats": utility_score_stats,
        "ratio_stats": ratio_stats,
        "paired_diff_stats": paired_diff_stats,
        "r2_diff_stats": r2_diff_stats,
        "trtr_stats": trtr_stats,
        "tstr_stats": tstr_stats,
        "missing_synthetic_classes_union": sorted(missing_classes_union),
        "splits_with_missing_classes": splits_with_missing_classes,
        "per_split_runs": per_split_runs,
        "failed_splits": failed_splits,
        "statistical_limitations": list(STATISTICAL_LIMITATIONS),
    }

    return {
        "target_column": first_rep["target_column"],
        "task_type": resolved_task,
        "model_family": first_rep["model_family"],
        "feature_columns": first_rep["feature_columns"],
        "real_train_rows": first_rep["real_train_rows"],
        "real_test_rows": first_rep["real_test_rows"],
        "synthetic_train_rows": first_rep["synthetic_train_rows"],
        "real_test_class_distribution": first_rep.get("real_test_class_distribution"),
        "class_balance_summary": first_rep.get("class_balance_summary"),
        "evaluation_confidence": first_rep.get("evaluation_confidence"),
        "reliability_warning": combined_warning,
        "trtr": trtr_means,
        "tstr": tstr_means,
        "primary_metric": first_rep["primary_metric"],
        "tstr_to_trtr_ratio": ratio_stats["mean"],
        "utility_score": utility_score_stats["mean"],
        "privacy_notice": first_rep["privacy_notice"],
        "repeated_evaluation": repeated_payload,
    }


def evaluate_utility_repeated_files(
    real_path: str | Path,
    synthetic_path: str | Path,
    config: RepeatedUtilityConfig,
    real_format: str | None = None,
    synthetic_format: str | None = None,
) -> dict[str, Any]:
    """Load real and synthetic datasets from disk and run repeated utility evaluation."""
    real_df = load_dataset(real_path, file_format=real_format)
    synthetic_df = load_dataset(synthetic_path, file_format=synthetic_format)
    return evaluate_utility_repeated_dataframes(real_df, synthetic_df, config)
