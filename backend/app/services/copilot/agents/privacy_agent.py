import json
from typing import Any

from app.services.copilot.context_schemas import ExperimentContext

PRIVACY_BOUNDARY_CAVEAT = (
    "Note: Empirical attack metrics (MIA, nearest-neighbor, attribute inference) "
    "measure observed risk indicators under a specific evaluation setup; they do not "
    "establish formal differential privacy or guarantee safety."
)

PRIVACY_SYSTEM_PROMPT = (
    "You are the SYNTHFORGE Privacy Analysis Specialist Agent.\n"
    "Your job is to explain empirical privacy attack results and Differential Privacy "
    "accountant metadata computed by SYNTHFORGE.\n"
    "Strict interpretation rules:\n"
    "1. Cite ONLY exact numbers from the Privacy JSON. Never invent scores or combine "
    "MIA, DCR, and attribute-inference metrics into a single averaged privacy score.\n"
    "2. If a metric is null, state it was not evaluated/not applicable — never treat missing as zero.\n"
    "3. MIA ROC-AUC near 0.5 indicates near-random discrimination in that evaluated setup; "
    "it does NOT prove privacy.\n"
    "4. A zero exact_match_rate does NOT prove absence of disclosure risk; explain close_match_rate "
    "and DCR, and note that nearest-neighbor results depend on preprocessing, distance metric, and features.\n"
    "5. Empirical attack metrics NEVER establish a formal Differential Privacy guarantee.\n"
    "6. Only describe DP as formally verified if differential_privacy.verified is true "
    "(dp_status == 'dp_verified'). Always keep achieved_epsilon distinct from requested_epsilon "
    "and mention delta, accountant_type, and assumptions when DP metadata is present."
)


def extract_privacy_payload(context: ExperimentContext) -> dict[str, Any]:
    """Extract empirical privacy metrics and DP accountant metadata separately."""
    privacy = context.privacy
    dp = context.differential_privacy

    privacy_block: dict[str, Any]
    if privacy is None:
        privacy_block = {"available": False}
    else:
        privacy_block = {
            "available": True,
            "privacy_evaluation_run_id": privacy.privacy_evaluation_run_id,
            "status": privacy.status,
            "membership_inference": {
                "applicable": privacy.mia_applicable,
                "roc_auc": privacy.mia_roc_auc,
                "attack_accuracy": privacy.mia_attack_accuracy,
                "attack_advantage": privacy.mia_attack_advantage,
                "risk_indicator": privacy.mia_risk_indicator,
            },
            "nearest_neighbor": {
                "applicable": privacy.nn_applicable,
                "exact_match_rate": privacy.nn_exact_match_rate,
                "close_match_rate": privacy.nn_close_match_rate,
                "min_dcr": privacy.nn_min_dcr,
                "median_dcr": privacy.nn_median_dcr,
                "dcr_split_ratio": privacy.nn_dcr_split_ratio,
                "risk_indicator": privacy.nn_risk_indicator,
            },
            "attribute_inference": [
                a.model_dump(mode="json") for a in privacy.attribute_inference
            ],
            "risk_indicators": privacy.risk_indicators,
            "limitations": privacy.limitations,
            "privacy_notice": privacy.privacy_notice,
        }

    return {
        "experiment": {
            "synthesis_run_id": context.experiment.synthesis_run_id,
            "dp_run_id": context.experiment.dp_run_id,
            "algorithm": context.experiment.algorithm,
            "dataset_version": context.experiment.dataset_version,
        },
        "empirical_privacy": privacy_block,
        "differential_privacy": dp.model_dump(mode="json"),
    }


def build_privacy_prompt(question: str, context: ExperimentContext) -> list:
    from langchain_core.messages import HumanMessage, SystemMessage

    payload = extract_privacy_payload(context)
    context_block = (
        "VERIFIED PRIVACY & DP CONTEXT:\n```json\n"
        f"{json.dumps(payload, indent=2)}\n```"
    )
    return [
        SystemMessage(content=PRIVACY_SYSTEM_PROMPT),
        SystemMessage(content=context_block),
        HumanMessage(content=question),
    ]


def validate_privacy_output(text: str, dp_verified: bool) -> str:
    cleaned = text.strip()
    if not cleaned:
        raise ValueError("Privacy agent returned an empty response")
    lower = cleaned.lower()
    if not dp_verified and "do not establish" not in lower and "does not establish" not in lower:
        cleaned = f"{cleaned}\n\n{PRIVACY_BOUNDARY_CAVEAT}"
    return cleaned


def run_privacy_agent(
    question: str,
    context: ExperimentContext | None,
    llm_client: Any,
) -> str:
    """Validate inputs, extract privacy/DP context, invoke LLM, and validate output."""
    if not question or not question.strip():
        raise ValueError("Question must not be empty")
    if context is None:
        raise ValueError("ExperimentContext is required for the Privacy Agent")

    has_dp_run = context.experiment.dp_run_id is not None
    if context.privacy is None and not has_dp_run:
        return (
            f"Privacy attack evaluation has not been run yet for {context.experiment.algorithm} "
            f"run {context.experiment.synthesis_run_id} (dataset version {context.experiment.dataset_version}). "
            f"Run a privacy evaluation to measure MIA, nearest-neighbor DCR, and attribute inference indicators.\n\n"
            f"{PRIVACY_BOUNDARY_CAVEAT}"
        )

    if context.privacy is not None and context.privacy.status != "succeeded" and not has_dp_run:
        return (
            f"The privacy evaluation ({context.privacy.privacy_evaluation_run_id}) for "
            f"{context.experiment.algorithm} has status '{context.privacy.status}', "
            f"so empirical privacy metrics are unavailable.\n\n{PRIVACY_BOUNDARY_CAVEAT}"
        )

    messages = build_privacy_prompt(question, context)
    response = llm_client.invoke(messages)
    return validate_privacy_output(
        str(response.content),
        dp_verified=context.differential_privacy.verified,
    )
