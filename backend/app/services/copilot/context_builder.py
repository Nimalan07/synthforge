import json

from app.services.copilot.context_schemas import ExperimentContext


def build_llm_context_prompt(context: ExperimentContext | None) -> str:
    """Format validated ExperimentContext into a safe, grounded LLM prompt block."""
    if context is None:
        return (
            "No specific experiment record was requested. Answer the user's "
            "general question accurately without inventing any experiment metrics."
        )

    payload = context.model_dump(mode="json")
    serialized = json.dumps(payload, indent=2)
    return (
        "Use ONLY the following verified SYNTHFORGE experiment context from PostgreSQL.\n"
        "Rules:\n"
        "1. Cite exact run IDs, dataset version, and metric values from this JSON.\n"
        "2. If a section or metric is null/missing, state that it has not been evaluated "
        "(never treat missing privacy metrics as zero).\n"
        "3. Never claim formal differential privacy unless differential_privacy.verified is true.\n\n"
        f"EXPERIMENT CONTEXT:\n```json\n{serialized}\n```"
    )
