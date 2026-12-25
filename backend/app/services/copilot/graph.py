import logging
import os
import re
import time
import uuid
from typing import Any, TypedDict

from app.core.database import SessionLocal
from app.services.copilot.agents.fidelity_agent import run_fidelity_agent
from app.services.copilot.agents.privacy_agent import run_privacy_agent
from app.services.copilot.agents.recommendation_agent import run_recommendation_agent
from app.services.copilot.agents.utility_agent import run_utility_agent
from app.services.copilot.context_builder import build_llm_context_prompt
from app.services.copilot.context_schemas import ExperimentContext
from app.services.copilot.context_service import get_experiment_context


class CopilotState(TypedDict):
    question: str
    organization_id: str | None
    synthesis_run_id: str | None
    dp_run_id: str | None
    dataset_id: str | None
    intent: str | None
    experiment_context: dict[str, Any] | None
    context_prompt: str
    answer: str


logger = logging.getLogger(__name__)

OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen3.5:4b")
OLLAMA_TIMEOUT_SECONDS = float(os.getenv("OLLAMA_TIMEOUT_SECONDS", "180"))
OLLAMA_KEEP_ALIVE = os.getenv("OLLAMA_KEEP_ALIVE", "30m")

SYSTEM_PROMPT = (
    "You are the SYNTHFORGE AI Copilot for an enterprise synthetic tabular data "
    "and privacy evaluation platform. Explain statistical fidelity, downstream ML "
    "utility (TSTR/TRTR), privacy attack indicators, and differential privacy "
    "accurately and concisely. Never invent metrics or claim formal differential "
    "privacy guarantees unless explicitly verified by a formal DP accountant."
)

llm: Any = None


def _get_llm() -> Any:
    global llm
    if llm is None:
        from langchain_ollama import ChatOllama

        llm = ChatOllama(
            model=OLLAMA_MODEL,
            base_url=OLLAMA_BASE_URL,
            temperature=0.2,
            num_predict=512,
            reasoning=False,
            keep_alive=OLLAMA_KEEP_ALIVE,
            client_kwargs={"timeout": OLLAMA_TIMEOUT_SECONDS},
        )
    return llm

_FIDELITY_KEYWORDS = (
    "fidelity",
    "distribution",
    "ks ",
    "ks-",
    "kolmogorov",
    "wasserstein",
    "tvd",
    "correlation",
    "missingness",
    "column",
)

_PRIVACY_KEYWORDS = (
    "privacy",
    "mia",
    "membership",
    "nearest",
    "dcr",
    "exact match",
    "close match",
    "attribute inference",
    "differential privacy",
    "epsilon",
    "dp-vae",
    "dp_vae",
    "leakage",
)

_UTILITY_KEYWORDS = (
    "utility",
    "tstr",
    "trtr",
    "accuracy",
    "f1",
    "precision",
    "recall",
    "roc-auc",
    "roc_auc",
    "mae",
    "rmse",
    "r2",
    "downstream",
)

_RECOMMENDATION_KEYWORDS = (
    "recommend",
    "what should i do",
    "next experiment",
    "suggest",
    "plan",
    "improve",
    "which generator",
)


def retrieve_context(state: CopilotState) -> dict:
    org_raw = state.get("organization_id")
    if not org_raw:
        return {
            "experiment_context": None,
            "context_prompt": build_llm_context_prompt(None),
        }

    org_id = uuid.UUID(org_raw)
    syn_id = uuid.UUID(state["synthesis_run_id"]) if state.get("synthesis_run_id") else None
    dp_id = uuid.UUID(state["dp_run_id"]) if state.get("dp_run_id") else None
    ds_id = uuid.UUID(state["dataset_id"]) if state.get("dataset_id") else None

    with SessionLocal() as db:
        ctx = get_experiment_context(
            db=db,
            organization_id=org_id,
            synthesis_run_id=syn_id,
            dp_run_id=dp_id,
            dataset_id=ds_id,
        )

    return {
        "experiment_context": ctx.model_dump(mode="json"),
        "context_prompt": build_llm_context_prompt(ctx),
    }


def route_intent(state: CopilotState) -> str:
    """Route to the appropriate specialized agent node."""
    explicit_intent = (state.get("intent") or "").lower().strip()
    if explicit_intent in ("fidelity", "privacy", "utility", "recommendation"):
        if explicit_intent == "recommendation" or state.get("experiment_context"):
            return f"{explicit_intent}_agent"

    q = (state.get("question") or "").lower()
    if any(kw in q for kw in _RECOMMENDATION_KEYWORDS):
        return "recommendation_agent"

    if not state.get("experiment_context"):
        return "generate_answer"

    has_fidelity = any(kw in q for kw in _FIDELITY_KEYWORDS)
    has_privacy = any(kw in q for kw in _PRIVACY_KEYWORDS)
    has_utility = any(kw in q for kw in _UTILITY_KEYWORDS)

    if has_privacy and not has_fidelity and not has_utility:
        return "privacy_agent"
    if has_utility and not has_fidelity and not has_privacy:
        return "utility_agent"
    if has_fidelity and not has_privacy and not has_utility:
        return "fidelity_agent"

    return "generate_answer"


_SCRIPT_TAG_RE = re.compile(r"<\s*(script|iframe)[^>]*>.*?<\s*/\s*\1\s*>", re.IGNORECASE | re.DOTALL)


def sanitize_copilot_output(text: str) -> str:
    """Strip executable HTML/script tags from LLM output and reject empty responses."""
    cleaned = _SCRIPT_TAG_RE.sub("[removed-unsafe-html]", text).strip()
    if not cleaned:
        raise ValueError("Copilot returned an empty response")
    return cleaned


def fidelity_agent_node(state: CopilotState) -> dict:
    ctx_data = state.get("experiment_context")
    ctx = ExperimentContext.model_validate(ctx_data) if ctx_data else None
    start_time = time.perf_counter()
    answer = sanitize_copilot_output(
        run_fidelity_agent(question=state["question"], context=ctx, llm_client=llm)
    )
    logger.info("Copilot fidelity_agent completed in %.2f seconds", time.perf_counter() - start_time)
    return {"answer": answer, "intent": "fidelity"}


def privacy_agent_node(state: CopilotState) -> dict:
    ctx_data = state.get("experiment_context")
    ctx = ExperimentContext.model_validate(ctx_data) if ctx_data else None
    start_time = time.perf_counter()
    answer = sanitize_copilot_output(
        run_privacy_agent(question=state["question"], context=ctx, llm_client=llm)
    )
    logger.info("Copilot privacy_agent completed in %.2f seconds", time.perf_counter() - start_time)
    return {"answer": answer, "intent": "privacy"}


def utility_agent_node(state: CopilotState) -> dict:
    ctx_data = state.get("experiment_context")
    ctx = ExperimentContext.model_validate(ctx_data) if ctx_data else None
    start_time = time.perf_counter()
    answer = sanitize_copilot_output(
        run_utility_agent(question=state["question"], context=ctx, llm_client=llm)
    )
    logger.info("Copilot utility_agent completed in %.2f seconds", time.perf_counter() - start_time)
    return {"answer": answer, "intent": "utility"}


def recommendation_agent_node(state: CopilotState) -> dict:
    ctx_data = state.get("experiment_context")
    ctx = ExperimentContext.model_validate(ctx_data) if ctx_data else None
    start_time = time.perf_counter()
    answer = sanitize_copilot_output(
        run_recommendation_agent(question=state["question"], context=ctx, llm_client=_get_llm())
    )
    logger.info("Copilot recommendation_agent completed in %.2f seconds", time.perf_counter() - start_time)
    return {"answer": answer, "intent": "recommendation"}


def generate_answer(state: CopilotState) -> dict:
    from langchain_core.messages import HumanMessage, SystemMessage

    context_prompt = state.get("context_prompt") or build_llm_context_prompt(None)
    start_time = time.perf_counter()
    response = _get_llm().invoke(
        [
            SystemMessage(content=SYSTEM_PROMPT),
            SystemMessage(content=context_prompt),
            HumanMessage(content=state["question"]),
        ]
    )
    logger.info("Copilot LLM inference completed in %.2f seconds", time.perf_counter() - start_time)
    return {"answer": sanitize_copilot_output(str(response.content)), "intent": "general"}


_copilot_graph: Any = None


def _get_copilot_graph() -> Any:
    global _copilot_graph
    if _copilot_graph is None:
        from langgraph.graph import END, START, StateGraph

        builder = StateGraph(CopilotState)
        builder.add_node("retrieve_context", retrieve_context)
        builder.add_node("fidelity_agent", fidelity_agent_node)
        builder.add_node("privacy_agent", privacy_agent_node)
        builder.add_node("utility_agent", utility_agent_node)
        builder.add_node("recommendation_agent", recommendation_agent_node)
        builder.add_node("generate_answer", generate_answer)
        builder.add_edge(START, "retrieve_context")
        builder.add_conditional_edges(
            "retrieve_context",
            route_intent,
            {
                "fidelity_agent": "fidelity_agent",
                "privacy_agent": "privacy_agent",
                "utility_agent": "utility_agent",
                "recommendation_agent": "recommendation_agent",
                "generate_answer": "generate_answer",
            },
        )
        builder.add_edge("fidelity_agent", END)
        builder.add_edge("privacy_agent", END)
        builder.add_edge("utility_agent", END)
        builder.add_edge("recommendation_agent", END)
        builder.add_edge("generate_answer", END)
        _copilot_graph = builder.compile()
    return _copilot_graph


def __getattr__(name: str) -> Any:
    if name == "copilot_graph":
        return _get_copilot_graph()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def invoke_copilot(
    question: str,
    organization_id: str | None = None,
    synthesis_run_id: str | None = None,
    dp_run_id: str | None = None,
    dataset_id: str | None = None,
    intent: str | None = None,
) -> dict[str, Any]:
    return _get_copilot_graph().invoke(
        {
            "question": question,
            "organization_id": organization_id,
            "synthesis_run_id": synthesis_run_id,
            "dp_run_id": dp_run_id,
            "dataset_id": dataset_id,
            "intent": intent,
            "experiment_context": None,
            "context_prompt": "",
            "answer": "",
        }
    )


def ask_copilot(
    question: str,
    organization_id: str | None = None,
    synthesis_run_id: str | None = None,
    dp_run_id: str | None = None,
    dataset_id: str | None = None,
    intent: str | None = None,
) -> str:
    result = invoke_copilot(
        question=question,
        organization_id=organization_id,
        synthesis_run_id=synthesis_run_id,
        dp_run_id=dp_run_id,
        dataset_id=dataset_id,
        intent=intent,
    )
    return result["answer"]
