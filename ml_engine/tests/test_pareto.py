import pytest

from synthforge_engine.benchmarking import compute_pareto_frontier


def test_pareto_frontier_identifies_nondominated_points():
    points = [
        {"synthesis_run_id": "run-a", "algorithm": "gaussian_copula", "utility_score": 85.0, "privacy_risk": 0.52},
        {"synthesis_run_id": "run-b", "algorithm": "ctgan", "utility_score": 92.0, "privacy_risk": 0.65},
        # Dominated by run-a (lower utility AND higher privacy risk)
        {"synthesis_run_id": "run-c", "algorithm": "tvae", "utility_score": 80.0, "privacy_risk": 0.60},
        # Dominated by run-b (same utility, higher risk)
        {"synthesis_run_id": "run-d", "algorithm": "tvae", "utility_score": 92.0, "privacy_risk": 0.70},
    ]
    res = compute_pareto_frontier(points, privacy_axis="mia_roc_auc")
    assert res["pareto_frontier_ids"] == ["run-a", "run-b"]
    assert "run-a" in res["dominated_by"]["run-c"]
    assert "run-b" in res["dominated_by"]["run-d"]


def test_pareto_rejects_unknown_privacy_axis():
    with pytest.raises(ValueError, match="Unsupported privacy_axis"):
        compute_pareto_frontier([], privacy_axis="combined_magic_score")
