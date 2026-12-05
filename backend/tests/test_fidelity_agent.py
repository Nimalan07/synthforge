from types import SimpleNamespace

import pytest

from app.services.copilot.agents.fidelity_agent import (
    FIDELITY_PRIVACY_CAVEAT,
    build_fidelity_prompt,
    run_fidelity_agent,
)
from app.services.copilot.context_schemas import (
    ColumnFidelityFinding,
    ExperimentContext,
    ExperimentMetadata,
    FidelityContext,
)
from app.services.copilot.graph import route_intent


def _make_context(
    fidelity: FidelityContext | None,
    algorithm: str = "ctgan",
) -> ExperimentContext:
    return ExperimentContext(
        experiment=ExperimentMetadata(
            synthesis_run_id="syn-1234",
            organization_id="org-1234",
            dataset_id="ds-1234",
            dataset_name="Customers",
            dataset_version_id="ver-1234",
            dataset_version=2,
            algorithm=algorithm,
            status="succeeded",
            requested_rows=1000,
            generated_rows=1000,
        ),
        fidelity=fidelity,
    )


def test_high_fidelity_explanation_and_privacy_caveat():
    ctx = _make_context(
        FidelityContext(
            evaluation_run_id="ev-high",
            status="succeeded",
            overall_score=0.912,
            numerical_similarity=0.93,
            categorical_similarity=0.90,
            correlation_similarity=0.89,
            missingness_similarity=0.95,
        )
    )
    captured = []

    class FakeLLM:
        def invoke(self, messages):
            captured.extend(messages)
            return SimpleNamespace(
                content="Overall fidelity is 0.912 with strong numerical similarity (0.93)."
            )

    answer = run_fidelity_agent("How is my fidelity?", ctx, FakeLLM())
    assert "0.912" in answer
    assert "does not establish privacy" in answer.lower()
    assert any("0.912" in m.content for m in captured)


def test_low_fidelity_with_weakest_columns():
    ctx = _make_context(
        FidelityContext(
            evaluation_run_id="ev-low",
            status="succeeded",
            overall_score=0.54,
            numerical_similarity=0.51,
            categorical_similarity=0.58,
            correlation_similarity=0.49,
            missingness_similarity=0.98,
            correlation_mean_abs_diff=0.22,
            weakest_numerical_columns=[
                ColumnFidelityFinding(
                    column="income",
                    score=0.42,
                    ks_statistic=0.38,
                    wasserstein_distance=14200.5,
                )
            ],
            weakest_categorical_columns=[
                ColumnFidelityFinding(
                    column="region",
                    score=0.55,
                    tvd=0.31,
                    category_coverage=0.75,
                    missing_categories_count=2,
                )
            ],
        )
    )
    messages = build_fidelity_prompt("Why is my fidelity score low?", ctx)
    prompt_text = "\n".join(m.content for m in messages)
    assert '"income"' in prompt_text
    assert "0.38" in prompt_text
    assert '"region"' in prompt_text
    assert "0.31" in prompt_text
    assert "Never invent column names" in prompt_text


def test_missing_fidelity_evaluation_does_not_call_llm():
    ctx = _make_context(fidelity=None)

    class FailIfCalledLLM:
        def invoke(self, messages):
            raise AssertionError("LLM should not be called when fidelity is missing")

    answer = run_fidelity_agent("Why is my fidelity low?", ctx, FailIfCalledLLM())
    assert "has not been evaluated" in answer.lower()
    assert FIDELITY_PRIVACY_CAVEAT in answer


def test_missing_individual_metrics_stay_null_not_zero():
    ctx = _make_context(
        FidelityContext(
            evaluation_run_id="ev-partial",
            status="succeeded",
            overall_score=0.81,
            numerical_similarity=0.81,
            categorical_similarity=None,
            correlation_similarity=None,
            missingness_similarity=0.99,
        )
    )
    messages = build_fidelity_prompt("Explain fidelity metrics", ctx)
    prompt_text = "\n".join(m.content for m in messages)
    assert '"categorical_similarity": null' in prompt_text
    assert '"correlation_similarity": null' in prompt_text


def test_empty_llm_output_rejected():
    ctx = _make_context(
        FidelityContext(evaluation_run_id="ev-1", status="succeeded", overall_score=0.8)
    )

    class EmptyLLM:
        def invoke(self, messages):
            return SimpleNamespace(content="   ")

    with pytest.raises(ValueError, match="empty response"):
        run_fidelity_agent("Explain fidelity", ctx, EmptyLLM())


def test_intent_router_routes_fidelity_questions():
    state_fidelity = {
        "question": "Why is my KS statistic high on income?",
        "experiment_context": {"experiment": {"algorithm": "ctgan"}},
        "intent": None,
    }
    assert route_intent(state_fidelity) == "fidelity_agent"

    state_mixed = {
        "question": "Why did fidelity reach 82% but utility only 61%?",
        "experiment_context": {"experiment": {"algorithm": "ctgan"}},
        "intent": None,
    }
    assert route_intent(state_mixed) == "generate_answer"
