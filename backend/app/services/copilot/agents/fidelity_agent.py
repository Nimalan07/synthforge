import json
from typing import Any

from app.services.copilot.context_schemas import ExperimentContext, FidelityContext

FIDELITY_PRIVACY_CAVEAT = (
    "Note: Statistical fidelity measures distributional similarity only; "
    "it does not establish privacy protection or differential privacy."
)

FIDELITY_SYSTEM_PROMPT = (
    "You are the SYNTHFORGE Statistical Fidelity Specialist Agent.\n"
    "Your job is to explain statistical fidelity results computed by SYNTHFORGE's "
    "deterministic evaluation engine.\n"
    "Strict rules:\n"
    "1. Cite ONLY the exact scores, column names, KS statistics, Wasserstein distances, "
    "TVD values, and correlation differences provided in the Fidelity JSON.\n"
    "2. Never invent column names, numerical scores, or percentages.\n"
    "3. If a metric is null, explicitly state it was not evaluated or not applicable.\n"
    "4. Explain what KS statistic (max CDF difference), Wasserstein distance (earth-mover "
    "distance), TVD (categorical frequency difference), and correlation preservation mean.\n"
    "5. When suggesting improvements for low fidelity, recommend tuning without blind "
    "overfitting/memorization.\n"
    "6. Never claim that high fidelity proves privacy or differential privacy."
)


def extract_fidelity_payload(context: ExperimentContext) -> dict[str, Any]:
    """Validate and extract only verified fidelity fields from ExperimentContext."""
    fidelity: FidelityContext | None = context.fidelity
    if fidelity is None:
        return {"available": False, "reason": "No fidelity evaluation found."}

    return {
        "available": True,
        "synthesis_run_id": context.experiment.synthesis_run_id,
        "algorithm": context.experiment.algorithm,
        "dataset_version": context.experiment.dataset_version,
        "evaluation_run_id": fidelity.evaluation_run_id,
        "status": fidelity.status,
        "overall_score": fidelity.overall_score,
        "metrics": {
            "numerical_similarity": fidelity.numerical_similarity,
            "categorical_similarity": fidelity.categorical_similarity,
            "correlation_similarity": fidelity.correlation_similarity,
            "missingness_similarity": fidelity.missingness_similarity,
            "correlation_mean_abs_diff": fidelity.correlation_mean_abs_diff,
        },
        "weakest_numerical_columns": [
            c.model_dump(mode="json") for c in fidelity.weakest_numerical_columns
        ],
        "weakest_categorical_columns": [
            c.model_dump(mode="json") for c in fidelity.weakest_categorical_columns
        ],
        "privacy_notice": fidelity.privacy_notice,
    }


def build_fidelity_prompt(question: str, context: ExperimentContext) -> list:
    from langchain_core.messages import HumanMessage, SystemMessage

    payload = extract_fidelity_payload(context)
    context_block = (
        "VERIFIED FIDELITY CONTEXT:\n```json\n"
        f"{json.dumps(payload, indent=2)}\n```"
    )
    return [
        SystemMessage(content=FIDELITY_SYSTEM_PROMPT),
        SystemMessage(content=context_block),
        HumanMessage(content=question),
    ]


def validate_fidelity_output(text: str) -> str:
    cleaned = text.strip()
    if not cleaned:
        raise ValueError("Fidelity agent returned an empty response")
    lower = cleaned.lower()
    if "privacy" not in lower:
        cleaned = f"{cleaned}\n\n{FIDELITY_PRIVACY_CAVEAT}"
    return cleaned


def run_fidelity_agent(
    question: str,
    context: ExperimentContext | None,
    llm_client: Any,
) -> str:
    """Run input validation, metric extraction, LLM generation, and output validation."""
    if not question or not question.strip():
        raise ValueError("Question must not be empty")
    if context is None:
        raise ValueError("ExperimentContext is required for the Fidelity Agent")

    if context.fidelity is None:
        return (
            f"Statistical fidelity has not been evaluated yet for {context.experiment.algorithm} "
            f"run {context.experiment.synthesis_run_id} (dataset version {context.experiment.dataset_version}). "
            f"Run a fidelity evaluation first to inspect KS, Wasserstein, TVD, and correlation metrics.\n\n"
            f"{FIDELITY_PRIVACY_CAVEAT}"
        )

    if context.fidelity.status != "succeeded":
        return (
            f"The fidelity evaluation ({context.fidelity.evaluation_run_id}) for "
            f"{context.experiment.algorithm} currently has status '{context.fidelity.status}', "
            f"so authoritative fidelity scores are unavailable.\n\n{FIDELITY_PRIVACY_CAVEAT}"
        )

    messages = build_fidelity_prompt(question, context)
    response = llm_client.invoke(messages)
    return validate_fidelity_output(str(response.content))
