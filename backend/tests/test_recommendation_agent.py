from types import SimpleNamespace

import pytest

from app.services.copilot.agents.recommendation_agent import (
    build_deterministic_checks,
    run_recommendation_agent,
)
from app.services.copilot.context_schemas import (
    DifferentialPrivacyContext,
    ExperimentContext,
    ExperimentMetadata,
    FidelityContext,
    PrivacyContext,
    UtilityContext,
)
from app.services.copilot.graph import route_intent


def _make_ctx(**kwargs) -> ExperimentContext:
    return ExperimentContext(
        experiment=ExperimentMetadata(
            synthesis_run_id="syn-rec-1",
            organization_id="org-1",
            dataset_id="ds-1",
            dataset_name="Credit",
            dataset_version_id="ver-3",
            dataset_version=3,
            algorithm=kwargs.get("algorithm", "ctgan"),
            status="succeeded",
            requested_rows=1000,
            generated_rows=1000,
        ),
        fidelity=kwargs.get("fidelity"),
        utility=kwargs.get("utility"),
        privacy=kwargs.get("privacy"),
        differential_privacy=kwargs.get(
            "differential_privacy",
            DifferentialPrivacyContext(verified=False),
        ),
    )


def test_high_fidelity_low_utility_and_missing_privacy_checks():
    ctx = _make_ctx(
        fidelity=FidelityContext(evaluation_run_id="f1", status="succeeded", overall_score=0.90),
        utility=UtilityContext(
            utility_evaluation_run_id="u1",
            status="succeeded",
            target_column="default",
            utility_score=0.55,
            tstr_to_trtr_ratio=0.62,
        ),
        privacy=None,
    )
    checks = build_deterministic_checks(ctx)
    categories = {c["category"] for c in checks}
    assert "Utility" in categories
    assert "Privacy" in categories
    assert "Differential Privacy" in categories
    assert any("has not been run" in c["finding"].lower() for c in checks if c["category"] == "Privacy")


def test_low_fidelity_and_high_privacy_risk_checks():
    ctx = _make_ctx(
        fidelity=FidelityContext(evaluation_run_id="f2", status="succeeded", overall_score=0.58),
        privacy=PrivacyContext(
            privacy_evaluation_run_id="p2",
            status="succeeded",
            mia_roc_auc=0.74,
            nn_close_match_rate=0.22,
        ),
    )
    checks = build_deterministic_checks(ctx)
    assert any(c["category"] == "Fidelity" and "0.580" in c["finding"] for c in checks)
    assert any(c["category"] == "Privacy" and "0.740" in c["finding"] for c in checks)
    assert any(c["category"] == "Privacy" and "0.220" in c["finding"] for c in checks)


def test_dp_verified_vs_non_dp_checks():
    dp_verified_ctx = _make_ctx(
        algorithm="dp_vae",
        differential_privacy=DifferentialPrivacyContext(
            verified=True,
            dp_status="dp_verified",
            requested_epsilon=2.0,
            achieved_epsilon=1.9,
            delta=1e-5,
        ),
    )
    checks = build_deterministic_checks(dp_verified_ctx)
    assert not any(c["category"] == "Differential Privacy" for c in checks)

    non_dp_ctx = _make_ctx(algorithm="ctgan")
    checks_non_dp = build_deterministic_checks(non_dp_ctx)
    assert any(c["category"] == "Differential Privacy" and "verified=false" in c["finding"] for c in checks_non_dp)


def test_no_experiment_context_recommendation():
    checks = build_deterministic_checks(None)
    assert checks[0]["category"] == "Experiment Design"

    class FakeLLM:
        def invoke(self, msgs):
            return SimpleNamespace(content="Measured Findings: None. Suggested Next Steps: Upload and run synthesis.")

    answer = run_recommendation_agent("What should I do next?", None, FakeLLM())
    assert "Suggested Next Steps" in answer


def test_intent_router_routes_recommendation_questions():
    state = {
        "question": "My fidelity is 90% but utility is 55%. What should I do next?",
        "experiment_context": {"experiment": {"algorithm": "ctgan"}},
        "intent": None,
    }
    assert route_intent(state) == "recommendation_agent"
