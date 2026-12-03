from pathlib import Path
from typing import Any

import pandas as pd

from synthforge_engine.ingestion.loader import load_dataset
from synthforge_engine.privacy.attribute_inference import (
    run_attribute_inference_attack,
)
from synthforge_engine.privacy.mia import run_membership_inference_attack
from synthforge_engine.privacy.nearest_neighbor import (
    run_nearest_neighbor_disclosure,
)
from synthforge_engine.privacy.schemas import PrivacyConfig


def evaluate_privacy_dataframes(
    real_df: pd.DataFrame,
    synthetic_df: pd.DataFrame,
    config: PrivacyConfig | None = None,
) -> dict[str, Any]:
    """Run attack-specific privacy risk evaluations without collapsing into one arbitrary score."""
    if real_df.empty or synthetic_df.empty:
        raise ValueError("Both real and synthetic datasets must be non-empty")

    cfg = config or PrivacyConfig()
    common_cols = [
        str(c)
        for c in real_df.columns
        if str(c) in synthetic_df.columns
        and real_df[c].notna().any()
        and synthetic_df[c].notna().any()
    ]
    if not common_cols:
        raise ValueError("No common usable columns found between real and synthetic datasets")

    mia = run_membership_inference_attack(
        real_df=real_df,
        synthetic_df=synthetic_df,
        feature_columns=common_cols,
        holdout_ratio=cfg.holdout_ratio,
        calibration_ratio=cfg.calibration_ratio,
        random_seed=cfg.random_seed,
    )
    nn = run_nearest_neighbor_disclosure(
        real_df=real_df,
        synthetic_df=synthetic_df,
        feature_columns=common_cols,
        distance_threshold=cfg.nn_distance_threshold,
        holdout_ratio=cfg.holdout_ratio,
        random_seed=cfg.random_seed,
    )
    attr = run_attribute_inference_attack(
        real_df=real_df,
        synthetic_df=synthetic_df,
        sensitive_columns=cfg.sensitive_columns,
        quasi_identifier_columns=cfg.quasi_identifier_columns,
        random_seed=cfg.random_seed,
    )

    risk_indicators = {
        "membership_inference": mia.get("risk_indicator", "not_applicable"),
        "nearest_neighbor": nn.get("risk_indicator", "not_applicable"),
        "attribute_inference": (
            max(
                (
                    v.get("risk_indicator", "low")
                    for v in attr["attributes"].values()
                    if v.get("applicable")
                ),
                key=lambda r: {"low": 1, "moderate": 2, "high": 3}.get(r, 0),
                default="not_applicable",
            )
            if attr.get("applicable")
            else "not_applicable"
        ),
    }

    return {
        "common_columns": common_cols,
        "risk_indicators": risk_indicators,
        "membership_inference": mia,
        "nearest_neighbor": nn,
        "attribute_inference": attr,
        "limitations": [
            "Observed attack metrics reflect empirical risk indicators under specific distance/model assumptions.",
            "Low observed attack success does not prove a dataset is safe or differentially private.",
            "Gaussian Copula, CTGAN, and TVAE remain non-DP unless trained with explicit differential privacy.",
        ],
        "privacy_notice": (
            "Observed attack metrics measure empirical risk indicators; "
            "they do not establish differential privacy or guarantee safety."
        ),
    }


def evaluate_privacy_files(
    real_path: str | Path,
    synthetic_path: str | Path,
    config: PrivacyConfig | None = None,
    real_format: str | None = None,
    synthetic_format: str | None = None,
) -> dict[str, Any]:
    real_df = load_dataset(real_path, file_format=real_format)
    synthetic_df = load_dataset(synthetic_path, file_format=synthetic_format)
    return evaluate_privacy_dataframes(real_df, synthetic_df, config=config)
