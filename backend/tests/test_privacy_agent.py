from types import SimpleNamespace

import pytest

from app.services.copilot.agents.privacy_agent import (
    PRIVACY_BOUNDARY_CAVEAT,
    build_privacy_prompt,
    extract_privacy_payload,
    run_privacy_agent,
)
from app.services.copilot.context_schemas import (
    AttributeInferenceFinding,
    DifferentialPrivacyContext,
    ExperimentContext,
    ExperimentMetadata,
    PrivacyContext,
)
from app.services.copilot.graph import route_intent


def _make_privacy_context(
    privacy: PrivacyContext | None = None,
    dp: DifferentialPrivacyContext | None = None,
    dp_run_id: str | None = None,
) -> ExperimentContext:
    return ExperimentContext(
        experiment=ExperimentMetadata(
            synthesis_run_id=None if dp_run_id else "syn-priv-1",
            dp_run_id=dp_run_id,
            organization_id="org-1",
            dataset_id="ds-1",
            dataset_name="Patients",
            dataset_version_id="ver-1",
            dataset_version=1,
            algorithm="dp_vae" if dp_run_id else "ctgan",
            status="succeeded",
            requested_rows=500,
            generated_rows=500,
        ),
        privacy=privacy,
        differential_privacy=dp or DifferentialPrivacyContext(verified=False),
    )


def test_privacy_agent_extracts_mia_nn_and_attribute_without_combined_score():
    ctx = _make_privacy_context(
        privacy=PrivacyContext(
            privacy_evaluation_run_id="priv-1",
            status="succeeded",
            mia_applicable=True,
            mia_roc_auc=0.54,
            mia_attack_accuracy=0.53,
            mia_attack_advantage=0.06,
            mia_risk_indicator="low",
            nn_applicable=True,
            nn_exact_match_rate=0.0,
            nn_close_match_rate=0.08,
            nn_min_dcr=0.02,
            nn_median_dcr=0.41,
            nn_dcr_split_ratio=0.97,
            nn_risk_indicator="moderate",
            attribute_inference=[
                AttributeInferenceFinding(
                    attribute="income",
                    applicable=True,
                    task_type="regression",
                    metric="r2",
                    attack_score=0.42,
                    baseline_score=0.10,
                    inference_advantage=0.32,
                    risk_indicator="elevated",
                )
            ],
            risk_indicators={"mia": "low", "nearest_neighbor": "moderate"},
        )
    )

    payload = extract_privacy_payload(ctx)
    assert "combined_privacy_score" not in payload["empirical_privacy"]
    assert payload["empirical_privacy"]["membership_inference"]["roc_auc"] == 0.54
    assert payload["empirical_privacy"]["nearest_neighbor"]["exact_match_rate"] == 0.0
    assert payload["empirical_privacy"]["nearest_neighbor"]["close_match_rate"] == 0.08
    assert payload["empirical_privacy"]["attribute_inference"][0]["attribute"] == "income"

    captured = []

    class FakeLLM:
        def invoke(self, messages):
            captured.extend(messages)
            return SimpleNamespace(
                content="MIA ROC-AUC is 0.54 (near random discrimination in this setup)."
            )

    answer = run_privacy_agent("What does my MIA ROC-AUC of 0.54 mean?", ctx, FakeLLM())
    assert "0.54" in answer
    assert "do not establish formal differential privacy" in answer.lower()
    assert any("never invent scores or combine" in m.content.lower() for m in captured)


def test_missing_privacy_evaluation_returns_deterministic_message():
    ctx = _make_privacy_context(privacy=None)

    class FailIfCalledLLM:
        def invoke(self, messages):
            raise AssertionError("LLM must not be called when privacy evaluation is missing")

    answer = run_privacy_agent("Is my dataset safe?", ctx, FailIfCalledLLM())
    assert "has not been run" in answer.lower()
    assert PRIVACY_BOUNDARY_CAVEAT in answer


def test_missing_individual_privacy_metrics_remain_null():
    ctx = _make_privacy_context(
        privacy=PrivacyContext(
            privacy_evaluation_run_id="priv-partial",
            status="succeeded",
            mia_applicable=False,
            mia_roc_auc=None,
            nn_applicable=True,
            nn_exact_match_rate=0.0,
            nn_close_match_rate=None,
        )
    )
    messages = build_privacy_prompt("Explain privacy metrics", ctx)
    text = "\n".join(m.content for m in messages)
    assert '"roc_auc": null' in text
    assert '"close_match_rate": null' in text


def test_dp_vae_experimental_vs_verified_metadata():
    ctx = _make_privacy_context(
        dp_run_id="dp-1",
        dp=DifferentialPrivacyContext(
            verified=False,
            dp_status="experimental",
            requested_epsilon=2.0,
            achieved_epsilon=1.94,
            delta=1e-5,
            noise_multiplier=1.1,
            max_grad_norm=1.0,
            accountant_type="rdp",
            secure_rng=False,
            assumptions=["Clamped bounds"],
        ),
    )
    messages = build_privacy_prompt("Does my DP-VAE provide differential privacy?", ctx)
    text = "\n".join(m.content for m in messages)
    assert '"verified": false' in text
    assert '"dp_status": "experimental"' in text
    assert '"achieved_epsilon": 1.94' in text
    assert '"requested_epsilon": 2.0' in text


def test_empty_privacy_llm_output_rejected():
    ctx = _make_privacy_context(
        privacy=PrivacyContext(privacy_evaluation_run_id="priv-1", status="succeeded")
    )

    class EmptyLLM:
        def invoke(self, messages):
            return SimpleNamespace(content="")

    with pytest.raises(ValueError, match="empty response"):
        run_privacy_agent("Explain privacy", ctx, EmptyLLM())


def test_intent_router_routes_privacy_questions():
    state = {
        "question": "Why is my exact match rate zero but close match rate non-zero?",
        "experiment_context": {"experiment": {"algorithm": "ctgan"}},
        "intent": None,
    }
    assert route_intent(state) == "privacy_agent"

    dp_state = {
        "question": "Does my DP-VAE satisfy differential privacy?",
        "experiment_context": {"experiment": {"algorithm": "dp_vae"}},
        "intent": None,
    }
    assert route_intent(dp_state) == "privacy_agent"
