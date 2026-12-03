from typing import Any

from synthforge_engine.evaluation.schemas import FidelityWeights


def compute_fidelity_score(
    component_scores: dict[str, float | None],
    weights: FidelityWeights | None = None,
) -> dict[str, Any]:
    """Compute weighted overall fidelity score (0-100) with automatic renormalization."""
    w = weights or FidelityWeights()
    raw_weights = {
        "numerical": w.numerical,
        "categorical": w.categorical,
        "correlation": w.correlation,
        "missingness": w.missingness,
    }

    applicable: dict[str, float] = {}
    excluded: list[str] = []

    for name, score in component_scores.items():
        if score is not None and raw_weights.get(name, 0.0) > 0:
            applicable[name] = float(score)
        else:
            excluded.append(name)

    if not applicable:
        return {
            "overall_score": 0.0,
            "applied_weights": {},
            "excluded_components": sorted(excluded),
        }

    weight_sum = sum(raw_weights[k] for k in applicable)
    applied_weights = {k: round(raw_weights[k] / weight_sum, 6) for k in applicable}
    weighted_score = sum(
        applicable[k] * (raw_weights[k] / weight_sum) for k in applicable
    )

    return {
        "overall_score": round(weighted_score * 100.0, 2),
        "applied_weights": applied_weights,
        "excluded_components": sorted(excluded),
    }
