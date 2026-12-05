from types import SimpleNamespace

import pytest

from app.services.copilot.agents.utility_agent import (
    UTILITY_PRIVACY_CAVEAT,
    build_utility_prompt,
    run_utility_agent,
)
from app.services.copilot.context_schemas import (
    ExperimentContext,
    ExperimentMetadata,
    UtilityContext,
)
from app.services.copilot.graph import route_intent


def _make_utility_context(utility: UtilityContext | None) -> ExperimentContext:
    return ExperimentContext(
        experiment=ExperimentMetadata(
            synthesis_run_id="syn-util-1",
            organization_id="org-1",
            dataset_id="ds-1",
            dataset_name="Loans",
            dataset_version_id="ver-1",
            dataset_version=1,
            algorithm="ctgan",
            status="succeeded",
            requested_rows=1000,
            generated_rows=1000,
        ),
        utility=utility,
    )


def test_classification_high_and_low_tstr_and_missing_roc_auc():
    ctx = _make_utility_context(
        UtilityContext(
            utility_evaluation_run_id="ut-1",
            status="succeeded",
            target_column="approved",
            task_type="classification",
            model_family="random_forest",
            primary_metric="f1",
            utility_score=0.61,
            tstr_to_trtr_ratio=0.72,
            trtr_metrics={"accuracy": 0.88, "precision": 0.87, "recall": 0.88, "f1": 0.86, "roc_auc": 0.91},
            tstr_metrics={"accuracy": 0.65, "precision": 0.64, "recall": 0.65, "f1": 0.62, "roc_auc": None},
        )
    )
    messages = build_utility_prompt("Why is TSTR lower than TRTR?", ctx)
    text = "\n".join(m.content for m in messages)
    assert '"roc_auc": null' in text
    assert '"tstr_to_trtr_ratio": 0.72' in text

    class FakeLLM:
        def invoke(self, msgs):
            return SimpleNamespace(content="TSTR F1 (0.62) trails TRTR F1 (0.86).")

    answer = run_utility_agent("Why is my utility score low?", ctx, FakeLLM())
    assert "0.62" in answer
    assert UTILITY_PRIVACY_CAVEAT in answer


def test_regression_task_metrics():
    ctx = _make_utility_context(
        UtilityContext(
            utility_evaluation_run_id="ut-reg",
            status="succeeded",
            target_column="income",
            task_type="regression",
            model_family="linear",
            primary_metric="r2",
            utility_score=0.84,
            tstr_to_trtr_ratio=0.93,
            trtr_metrics={"mae": 3100.0, "rmse": 4200.0, "r2": 0.90},
            tstr_metrics={"mae": 3500.0, "rmse": 4600.0, "r2": 0.84},
        )
    )
    messages = build_utility_prompt("Explain regression utility", ctx)
    text = "\n".join(m.content for m in messages)
    assert '"mae": 3500.0' in text
    assert '"rmse": 4600.0' in text
    assert '"r2": 0.84' in text


def test_missing_utility_evaluation_deterministic():
    ctx = _make_utility_context(utility=None)

    class FailIfCalledLLM:
        def invoke(self, msgs):
            raise AssertionError("LLM must not be called when utility evaluation is missing")

    answer = run_utility_agent("What is my utility score?", ctx, FailIfCalledLLM())
    assert "has not been evaluated" in answer.lower()
    assert UTILITY_PRIVACY_CAVEAT in answer


def test_empty_utility_llm_output_rejected():
    ctx = _make_utility_context(
        UtilityContext(utility_evaluation_run_id="ut-1", status="succeeded")
    )

    class EmptyLLM:
        def invoke(self, msgs):
            return SimpleNamespace(content=" ")

    with pytest.raises(ValueError, match="empty response"):
        run_utility_agent("Explain utility", ctx, EmptyLLM())


def test_intent_router_routes_utility_questions():
    state = {
        "question": "Why is my TSTR accuracy lower than TRTR?",
        "experiment_context": {"experiment": {"algorithm": "ctgan"}},
        "intent": None,
    }
    assert route_intent(state) == "utility_agent"
