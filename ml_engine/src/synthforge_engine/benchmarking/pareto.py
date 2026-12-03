from typing import Any

SUPPORTED_PRIVACY_AXES = {
    "mia_roc_auc": "Membership Inference ROC-AUC (lower is lower risk)",
    "nn_close_match_rate": "Nearest Neighbour Close-Match Rate (lower is lower risk)",
    "nn_exact_match_rate": "Nearest Neighbour Exact-Match Rate (lower is lower risk)",
    "attr_max_advantage": "Max Attribute Inference Advantage (lower is lower risk)",
}


def compute_pareto_frontier(
    points: list[dict[str, Any]],
    privacy_axis: str = "mia_roc_auc",
) -> dict[str, Any]:
    """Identify Pareto-optimal experiments (maximize utility_score, minimize privacy_risk)."""
    if privacy_axis not in SUPPORTED_PRIVACY_AXES:
        raise ValueError(
            f"Unsupported privacy_axis '{privacy_axis}'. Choose from: {sorted(SUPPORTED_PRIVACY_AXES)}"
        )

    valid_points: list[dict[str, Any]] = []
    for p in points:
        util = p.get("utility_score")
        priv = p.get("privacy_risk")
        if util is None or priv is None:
            continue
        valid_points.append(
            {
                "synthesis_run_id": str(p["synthesis_run_id"]),
                "algorithm": p.get("algorithm"),
                "utility_score": float(util),
                "privacy_risk": float(priv),
            }
        )

    dominated_map: dict[str, list[str]] = {
        p["synthesis_run_id"]: [] for p in valid_points
    }

    for i, b in enumerate(valid_points):
        for j, a in enumerate(valid_points):
            if i == j:
                continue
            a_better_or_eq = (
                a["utility_score"] >= b["utility_score"]
                and a["privacy_risk"] <= b["privacy_risk"]
            )
            a_strictly_better = (
                a["utility_score"] > b["utility_score"]
                or a["privacy_risk"] < b["privacy_risk"]
            )
            if a_better_or_eq and a_strictly_better:
                dominated_map[b["synthesis_run_id"]].append(a["synthesis_run_id"])

    frontier_ids = [
        p["synthesis_run_id"]
        for p in sorted(valid_points, key=lambda x: (x["privacy_risk"], -x["utility_score"]))
        if len(dominated_map[p["synthesis_run_id"]]) == 0
    ]

    return {
        "privacy_axis": privacy_axis,
        "privacy_axis_label": SUPPORTED_PRIVACY_AXES[privacy_axis],
        "pareto_frontier_ids": frontier_ids,
        "dominated_by": dominated_map,
    }
