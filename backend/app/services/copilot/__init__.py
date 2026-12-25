from app.services.copilot.context_builder import build_llm_context_prompt
from app.services.copilot.context_schemas import ExperimentContext
from app.services.copilot.context_service import get_experiment_context
from app.services.copilot.graph import ask_copilot


def __getattr__(name: str):
    if name == "copilot_graph":
        from app.services.copilot.graph import copilot_graph

        return copilot_graph
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "ExperimentContext",
    "ask_copilot",
    "build_llm_context_prompt",
    "copilot_graph",
    "get_experiment_context",
]
