from pathlib import Path
from typing import Any

import pandas as pd

from synthforge_engine.evaluation.categorical import evaluate_categorical
from synthforge_engine.evaluation.correlation import evaluate_correlation
from synthforge_engine.evaluation.fidelity import compute_fidelity_score
from synthforge_engine.evaluation.missingness import evaluate_missingness
from synthforge_engine.evaluation.numerical import evaluate_numerical
from synthforge_engine.evaluation.schema_comparison import compare_schemas
from synthforge_engine.evaluation.schemas import EvaluationConfig
from synthforge_engine.ingestion.loader import load_dataset


def evaluate_dataframes(
    real_df: pd.DataFrame,
    synthetic_df: pd.DataFrame,
    config: EvaluationConfig | None = None,
) -> dict[str, Any]:
    """Run deterministic statistical fidelity evaluation between real and synthetic DataFrames."""
    if real_df.empty or synthetic_df.empty:
        raise ValueError("Both real and synthetic datasets must be non-empty")

    cfg = config or EvaluationConfig()
    schema_report = compare_schemas(
        real_df,
        synthetic_df,
        min_sample_size=cfg.min_sample_size,
    )
    if not schema_report["common_columns"]:
        raise ValueError("No common columns found between real and synthetic datasets")

    num_res = evaluate_numerical(
        real_df,
        synthetic_df,
        schema_report["compatible_numerical"],
    )
    cat_res = evaluate_categorical(
        real_df,
        synthetic_df,
        schema_report["compatible_categorical"],
    )
    corr_res = evaluate_correlation(
        real_df,
        synthetic_df,
        schema_report["compatible_numerical"],
    )
    miss_res = evaluate_missingness(
        real_df,
        synthetic_df,
        schema_report["common_columns"],
    )

    component_scores = {
        "numerical": num_res["score"],
        "categorical": cat_res["score"],
        "correlation": corr_res["score"],
        "missingness": miss_res["score"],
    }
    fidelity = compute_fidelity_score(component_scores, weights=cfg.weights)

    return {
        "overall_score": fidelity["overall_score"],
        "metrics": {
            "numerical_similarity": num_res["score"],
            "categorical_similarity": cat_res["score"],
            "correlation_similarity": corr_res["score"],
            "missingness_similarity": miss_res["score"],
        },
        "applied_weights": fidelity["applied_weights"],
        "excluded_components": fidelity["excluded_components"],
        "schema_comparison": schema_report,
        "details": {
            "numerical": num_res,
            "categorical": cat_res,
            "correlation": corr_res,
            "missingness": miss_res,
        },
        "warnings": schema_report["warnings"],
        "privacy_notice": "Statistical fidelity does not establish privacy protection.",
    }


def evaluate_files(
    real_path: str | Path,
    synthetic_path: str | Path,
    real_format: str | None = None,
    synthetic_format: str | None = None,
    config: EvaluationConfig | None = None,
) -> dict[str, Any]:
    """Load real and synthetic datasets from disk and run statistical fidelity evaluation."""
    real_df = load_dataset(real_path, file_format=real_format)
    synthetic_df = load_dataset(synthetic_path, file_format=synthetic_format)
    return evaluate_dataframes(real_df, synthetic_df, config=config)
