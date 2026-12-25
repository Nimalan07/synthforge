import json
from typing import Any

from app.services.copilot.context_schemas import ExperimentContext

RECOMMENDATION_SYSTEM_PROMPT = (
    "You are the SYNTHFORGE Experiment Planning & Recommendation Agent.\n"
    "Produce a structured, prioritized next-experiment plan grounded strictly in the "
    "retrieved experiment context and deterministic checks.\n"
    "Strict rules:\n"
    "1. Clearly separate 'Measured Findings' from 'Hypotheses' and 'Suggested Next Steps'.\n"
    "2. Never recommend a generator solely because its fidelity score is higher.\n"
    "3. Never call a non-DP generator private, and never claim formal DP unless "
    "differential_privacy.verified is true.\n"
    "4. Never fabricate expected improvement percentages (e.g. do not say '+15% utility').\n"
    "5. Remind users to compare generators (Gaussian Copula, CTGAN, TVAE, DP-VAE) on the "
    "exact same dataset version.\n"
    "6. Organize recommendations across relevant categories: Fidelity, Utility, Privacy, "
    "Generator, Differential Privacy, and Experiment Design."
)


def build_deterministic_checks(context: ExperimentContext | None) -> list[dict[str, str]]:
    """Run deterministic diagnostic checks over ExperimentContext before LLM planning."""
    if context is None:
        return [
            {
                "category": "Experiment Design",
                "finding": "No experiment context was selected.",
                "suggestion": "Select a synthesis run and run fidelity, utility, and privacy evaluations on the same dataset version.",
            }
        ]

    checks: list[dict[str, str]] = []

    # Fidelity checks
    if context.fidelity is None or context.fidelity.status != "succeeded":
        checks.append(
            {
                "category": "Fidelity",
                "finding": "Statistical fidelity has not been evaluated.",
                "suggestion": "Run statistical fidelity evaluation to measure numerical, categorical, and correlation similarity.",
            }
        )
    elif context.fidelity.overall_score is not None and context.fidelity.overall_score < 0.75:
        weak_cols = [c.column for c in context.fidelity.weakest_numerical_columns] + [
            c.column for c in context.fidelity.weakest_categorical_columns
        ]
        checks.append(
            {
                "category": "Fidelity",
                "finding": f"Overall fidelity score is {context.fidelity.overall_score:.3f}.",
                "suggestion": f"Inspect distribution mismatches on weaker columns ({', '.join(weak_cols) if weak_cols else 'see report'}) and test alternative generator hyperparameters without overfitting.",
            }
        )

    # Utility checks
    if context.utility is None or context.utility.status != "succeeded":
        checks.append(
            {
                "category": "Utility",
                "finding": "Downstream ML utility (TSTR/TRTR) has not been evaluated.",
                "suggestion": "Run TSTR/TRTR utility evaluation against your target column before choosing a generator.",
            }
        )
    elif (
        context.utility.tstr_to_trtr_ratio is not None
        and context.utility.tstr_to_trtr_ratio < 0.85
    ):
        checks.append(
            {
                "category": "Utility",
                "finding": f"TSTR-to-TRTR ratio is {context.utility.tstr_to_trtr_ratio:.3f} on target '{context.utility.target_column}'.",
                "suggestion": "Compare CTGAN, TVAE, and Gaussian Copula on the same dataset version and inspect categorical imbalance or predictive feature correlations.",
            }
        )

    # Privacy checks
    if context.privacy is None or context.privacy.status != "succeeded":
        checks.append(
            {
                "category": "Privacy",
                "finding": "Privacy attack evaluation has not been run.",
                "suggestion": "Run MIA, nearest-neighbor DCR, and attribute inference evaluation before selecting a synthetic dataset for release.",
            }
        )
    else:
        if context.privacy.mia_roc_auc is not None and context.privacy.mia_roc_auc >= 0.65:
            checks.append(
                {
                    "category": "Privacy",
                    "finding": f"Elevated MIA ROC-AUC ({context.privacy.mia_roc_auc:.3f}).",
                    "suggestion": "Investigate potential memorization, reduce training epochs or capacity, or evaluate DP-VAE.",
                }
            )
        if (
            context.privacy.nn_close_match_rate is not None
            and context.privacy.nn_close_match_rate >= 0.15
        ):
            checks.append(
                {
                    "category": "Privacy",
                    "finding": f"Elevated nearest-neighbor close-match rate ({context.privacy.nn_close_match_rate:.3f}).",
                    "suggestion": "Review distance-to-closest-record (DCR) and consider stronger regularization or DP-VAE.",
                }
            )

    # Differential Privacy check
    if not context.differential_privacy.verified:
        checks.append(
            {
                "category": "Differential Privacy",
                "finding": (
                    f"DP status is '{context.differential_privacy.dp_status or 'non_dp'}' (verified=false)."
                ),
                "suggestion": "Do not treat this run as formally differentially private; if formal DP is required, use DP-VAE and verify accountant metadata and preprocessing bounds.",
            }
        )

    # Comparable experiment design reminder
    checks.append(
        {
            "category": "Experiment Design",
            "finding": f"Current run uses {context.experiment.algorithm} on dataset version {context.experiment.dataset_version}.",
            "suggestion": f"Run comparative experiments strictly against dataset version {context.experiment.dataset_version} in the Trade-off Lab.",
        }
    )

    return checks


def build_recommendation_prompt(
    question: str,
    context: ExperimentContext | None,
) -> list:
    checks = build_deterministic_checks(context)
    payload: dict[str, Any] = {
        "deterministic_checks": checks,
        "experiment_context": context.model_dump(mode="json") if context else None,
    }
    context_block = (
        "VERIFIED DIAGNOSTICS & EXPERIMENT CONTEXT:\n```json\n"
        f"{json.dumps(payload, indent=2)}\n```"
    )
    from langchain_core.messages import HumanMessage, SystemMessage

    return [
        SystemMessage(content=RECOMMENDATION_SYSTEM_PROMPT),
        SystemMessage(content=context_block),
        HumanMessage(content=question),
    ]


def validate_recommendation_output(text: str) -> str:
    cleaned = text.strip()
    if not cleaned:
        raise ValueError("Recommendation agent returned an empty response")
    return cleaned


def run_recommendation_agent(
    question: str,
    context: ExperimentContext | None,
    llm_client: Any,
) -> str:
    if not question or not question.strip():
        raise ValueError("Question must not be empty")
    messages = build_recommendation_prompt(question, context)
    response = llm_client.invoke(messages)
    return validate_recommendation_output(str(response.content))
