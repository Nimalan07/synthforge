import uuid
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from synthforge_engine.benchmarking import (
    SUPPORTED_PRIVACY_AXES,
    compute_pareto_frontier,
)

from app.models import (
    DatasetVersion,
    EvaluationRun,
    PrivacyEvaluationRun,
    SynthesisRun,
    UtilityEvaluationRun,
)


def _extract_privacy_axis_value(
    privacy_summary: dict[str, Any] | None,
    privacy_axis: str,
) -> float | None:
    if not privacy_summary:
        return None
    return privacy_summary.get(privacy_axis)


def compare_version_experiments(
    dataset_id: uuid.UUID,
    version_number: int,
    privacy_axis: str = "mia_roc_auc",
    algorithm: str | None = None,
    run_ids: list[uuid.UUID] | None = None,
    db: Session = ...,
) -> dict[str, Any]:
    if privacy_axis not in SUPPORTED_PRIVACY_AXES:
        raise HTTPException(
            status_code=422,
            detail=f"Unsupported privacy_axis '{privacy_axis}'. Choose from: {sorted(SUPPORTED_PRIVACY_AXES)}",
        )

    version = db.scalar(
        select(DatasetVersion).where(
            DatasetVersion.dataset_id == dataset_id,
            DatasetVersion.version_number == version_number,
        )
    )
    if version is None:
        raise HTTPException(status_code=404, detail="Dataset version not found")

    if run_ids:
        requested_runs = db.scalars(
            select(SynthesisRun).where(SynthesisRun.id.in_(run_ids))
        ).all()
        if len(requested_runs) != len(set(run_ids)):
            raise HTTPException(
                status_code=404,
                detail="One or more requested synthesis runs were not found",
            )
        mismatched = [
            str(r.id) for r in requested_runs if r.dataset_version_id != version.id
        ]
        if mismatched:
            raise HTTPException(
                status_code=422,
                detail="All compared synthesis runs must belong to the same dataset version",
            )

    query = (
        select(SynthesisRun)
        .where(
            SynthesisRun.dataset_version_id == version.id,
            SynthesisRun.status == "succeeded",
        )
        .order_by(SynthesisRun.created_at.desc())
    )
    if algorithm:
        query = query.where(SynthesisRun.algorithm == algorithm.strip().lower())
    if run_ids:
        query = query.where(SynthesisRun.id.in_(run_ids))

    syn_runs = db.scalars(query).all()

    items: list[dict[str, Any]] = []
    pareto_inputs: list[dict[str, Any]] = []
    warnings: list[str] = []
    incomplete_count = 0

    for syn in syn_runs:
        latest_eval = db.scalar(
            select(EvaluationRun)
            .where(
                EvaluationRun.synthesis_run_id == syn.id,
                EvaluationRun.status == "succeeded",
            )
            .order_by(EvaluationRun.created_at.desc())
            .limit(1)
        )
        latest_util = db.scalar(
            select(UtilityEvaluationRun)
            .where(
                UtilityEvaluationRun.synthesis_run_id == syn.id,
                UtilityEvaluationRun.status == "succeeded",
            )
            .order_by(UtilityEvaluationRun.created_at.desc())
            .limit(1)
        )
        latest_priv = db.scalar(
            select(PrivacyEvaluationRun)
            .where(
                PrivacyEvaluationRun.synthesis_run_id == syn.id,
                PrivacyEvaluationRun.status == "succeeded",
            )
            .order_by(PrivacyEvaluationRun.created_at.desc())
            .limit(1)
        )

        fidelity_summary = None
        if latest_eval is not None:
            m = (latest_eval.results or {}).get("metrics", {})
            fidelity_summary = {
                "evaluation_id": latest_eval.id,
                "overall_score": latest_eval.overall_score,
                "numerical_similarity": m.get("numerical_similarity"),
                "categorical_similarity": m.get("categorical_similarity"),
                "correlation_similarity": m.get("correlation_similarity"),
                "missingness_similarity": m.get("missingness_similarity"),
            }

        utility_summary = None
        if latest_util is not None:
            utility_summary = {
                "utility_id": latest_util.id,
                "utility_score": latest_util.utility_score,
                "tstr_to_trtr_ratio": latest_util.tstr_to_trtr_ratio,
                "task_type": latest_util.task_type,
                "target_column": latest_util.target_column,
                "model_family": latest_util.model_family,
            }

        privacy_summary = None
        if latest_priv is not None:
            p_res = latest_priv.results or {}
            mia = p_res.get("membership_inference", {})
            nn = p_res.get("nearest_neighbor", {})
            attr_map = p_res.get("attribute_inference", {}).get("attributes", {})
            attr_advs = [
                v.get("inference_advantage")
                for v in attr_map.values()
                if v.get("applicable") and v.get("inference_advantage") is not None
            ]
            privacy_summary = {
                "privacy_id": latest_priv.id,
                "risk_indicators": latest_priv.risk_indicators,
                "mia_roc_auc": mia.get("roc_auc"),
                "mia_advantage": mia.get("attack_advantage"),
                "nn_exact_match_rate": nn.get("exact_match_rate"),
                "nn_close_match_rate": nn.get("close_match_rate"),
                "nn_min_dcr": nn.get("min_dcr"),
                "attr_max_advantage": max(attr_advs) if attr_advs else None,
            }

        selected_risk = _extract_privacy_axis_value(privacy_summary, privacy_axis)
        util_score = utility_summary["utility_score"] if utility_summary else None
        is_complete = util_score is not None and selected_risk is not None

        if not is_complete:
            incomplete_count += 1
        else:
            pareto_inputs.append(
                {
                    "synthesis_run_id": str(syn.id),
                    "algorithm": syn.algorithm,
                    "utility_score": util_score,
                    "privacy_risk": selected_risk,
                }
            )

        items.append(
            {
                "synthesis_run_id": syn.id,
                "dataset_version_id": syn.dataset_version_id,
                "algorithm": syn.algorithm,
                "requested_rows": syn.requested_rows,
                "generated_rows": syn.generated_rows,
                "configuration": syn.configuration,
                "created_at": syn.created_at,
                "fidelity": fidelity_summary,
                "utility": utility_summary,
                "privacy": privacy_summary,
                "selected_privacy_risk": selected_risk,
                "is_complete_for_tradeoff": is_complete,
                "is_pareto_optimal": False,
                "dominated_by": [],
            }
        )

    pareto = compute_pareto_frontier(pareto_inputs, privacy_axis=privacy_axis)
    frontier_set = set(pareto["pareto_frontier_ids"])
    dominated_map = pareto["dominated_by"]

    for item in items:
        sid = str(item["synthesis_run_id"])
        if item["is_complete_for_tradeoff"]:
            item["is_pareto_optimal"] = sid in frontier_set
            item["dominated_by"] = dominated_map.get(sid, [])

    if incomplete_count > 0:
        warnings.append(
            f"{incomplete_count} synthesis run(s) are missing utility or '{privacy_axis}' privacy evaluations and were excluded from the Pareto frontier."
        )

    return {
        "dataset_id": dataset_id,
        "version_number": version_number,
        "dataset_version_id": version.id,
        "privacy_axis": privacy_axis,
        "privacy_axis_label": SUPPORTED_PRIVACY_AXES[privacy_axis],
        "supported_privacy_axes": SUPPORTED_PRIVACY_AXES,
        "total_runs": len(items),
        "comparable_runs": len(pareto_inputs),
        "pareto_frontier_ids": pareto["pareto_frontier_ids"],
        "items": items,
        "warnings": warnings,
        "privacy_notice": (
            "Observed trade-offs reflect empirical attack indicators and ML utility; "
            "they do not establish differential privacy."
        ),
    }
