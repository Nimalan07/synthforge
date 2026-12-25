import json
from typing import Any

from app.services.copilot.context_schemas import ExperimentContext

UTILITY_PRIVACY_CAVEAT = (
    "Note: High downstream ML utility (TSTR) does not establish privacy protection "
    "or differential privacy."
)

UTILITY_SYSTEM_PROMPT = (
    "You are the SYNTHFORGE Downstream ML Utility Specialist Agent.\n"
    "Your job is to explain TSTR (Train on Synthetic, Test on Real) and TRTR "
    "(Train on Real, Test on Real) evaluation results computed by SYNTHFORGE.\n"
    "Strict rules:\n"
    "1. Cite ONLY exact numbers from the Utility JSON. Never invent metrics (e.g. if roc_auc is null, "
    "state it was not computed/applicable).\n"
    "2. Explain TSTR vs TRTR clearly and compare the primary metric and tstr_to_trtr_ratio.\n"
    "3. For classification, explain accuracy, precision, recall, F1, and ROC-AUC; for regression, "
    "explain MAE, RMSE, and R2.\n"
    "4. Do not confuse ML utility with statistical fidelity or privacy protection.\n"
    "5. Base improvement suggestions on actual metric gaps (e.g., feature-target relationship capture, "
    "class imbalance, model_family capacity)."
)


def extract_utility_payload(context: ExperimentContext) -> dict[str, Any]:
    utility = context.utility
    if utility is None:
        return {"available": False}

    return {
        "available": True,
        "synthesis_run_id": context.experiment.synthesis_run_id,
        "algorithm": context.experiment.algorithm,
        "dataset_version": context.experiment.dataset_version,
        "utility_evaluation_run_id": utility.utility_evaluation_run_id,
        "status": utility.status,
        "target_column": utility.target_column,
        "task_type": utility.task_type,
        "model_family": utility.model_family,
        "primary_metric": utility.primary_metric,
        "utility_score": utility.utility_score,
        "tstr_to_trtr_ratio": utility.tstr_to_trtr_ratio,
        "trtr": utility.trtr_metrics,
        "tstr": utility.tstr_metrics,
        "sample_counts": {
            "real_train_rows": utility.real_train_rows,
            "real_test_rows": utility.real_test_rows,
            "synthetic_train_rows": utility.synthetic_train_rows,
        },
        "privacy_notice": utility.privacy_notice,
    }


def build_utility_prompt(question: str, context: ExperimentContext) -> list:
    from langchain_core.messages import HumanMessage, SystemMessage

    payload = extract_utility_payload(context)
    context_block = (
        "VERIFIED UTILITY (TSTR/TRTR) CONTEXT:\n```json\n"
        f"{json.dumps(payload, indent=2)}\n```"
    )
    return [
        SystemMessage(content=UTILITY_SYSTEM_PROMPT),
        SystemMessage(content=context_block),
        HumanMessage(content=question),
    ]


def validate_utility_output(text: str) -> str:
    cleaned = text.strip()
    if not cleaned:
        raise ValueError("Utility agent returned an empty response")
    if "privacy" not in cleaned.lower():
        cleaned = f"{cleaned}\n\n{UTILITY_PRIVACY_CAVEAT}"
    return cleaned


def run_utility_agent(
    question: str,
    context: ExperimentContext | None,
    llm_client: Any,
) -> str:
    if not question or not question.strip():
        raise ValueError("Question must not be empty")
    if context is None:
        raise ValueError("ExperimentContext is required for the Utility Agent")

    if context.utility is None:
        return (
            f"Downstream ML utility (TSTR/TRTR) has not been evaluated yet for "
            f"{context.experiment.algorithm} run {context.experiment.synthesis_run_id} "
            f"(dataset version {context.experiment.dataset_version}). Run a utility evaluation "
            f"with a target column to compare TSTR against TRTR.\n\n{UTILITY_PRIVACY_CAVEAT}"
        )

    if context.utility.status != "succeeded":
        return (
            f"The utility evaluation ({context.utility.utility_evaluation_run_id}) has status "
            f"'{context.utility.status}', so TSTR/TRTR metrics are unavailable.\n\n"
            f"{UTILITY_PRIVACY_CAVEAT}"
        )

    messages = build_utility_prompt(question, context)
    response = llm_client.invoke(messages)
    return validate_utility_output(str(response.content))
