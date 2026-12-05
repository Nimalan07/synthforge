import json
from typing import Any
from urllib.request import urlopen

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models import Organization
from app.schemas.copilot import (
    CopilotCapability,
    CopilotChatRequest,
    CopilotChatResponse,
    CopilotHealthResponse,
)
from app.services.copilot.graph import (
    OLLAMA_BASE_URL,
    OLLAMA_MODEL,
    copilot_graph,
    invoke_copilot,
)

router = APIRouter(tags=["Copilot"])


@router.get("/copilot/health", response_model=CopilotHealthResponse)
def get_copilot_health() -> CopilotHealthResponse:
    ollama_status = "unreachable"
    model_available = False
    try:
        with urlopen(f"{OLLAMA_BASE_URL.rstrip('/')}/api/tags", timeout=1.5) as resp:
            if 200 <= resp.status < 300:
                ollama_status = "reachable"
                payload = json.loads(resp.read().decode("utf-8"))
                models = [m.get("name", "") for m in payload.get("models", [])]
                model_available = any(
                    m == OLLAMA_MODEL or m.startswith(f"{OLLAMA_MODEL}:")
                    for m in models
                )
    except Exception:
        ollama_status = "unreachable"

    graph_ready = copilot_graph is not None
    overall = (
        "healthy"
        if ollama_status == "reachable" and model_available and graph_ready
        else "degraded"
    )
    return CopilotHealthResponse(
        status=overall,
        ollama=ollama_status,
        model=OLLAMA_MODEL,
        model_available=model_available,
        graph_ready=graph_ready,
    )


@router.get("/copilot/capabilities", response_model=list[CopilotCapability])
def get_copilot_capabilities() -> list[CopilotCapability]:
    return [
        CopilotCapability(
            agent="fidelity",
            name="Fidelity Explanation Agent",
            description=(
                "Explains statistical fidelity scores, KS statistics, Wasserstein "
                "distances, TVD, correlation preservation, and weakest columns."
            ),
            example_question="Why is my fidelity score low and which columns differ most?",
        ),
        CopilotCapability(
            agent="privacy",
            name="Privacy Analysis Agent",
            description=(
                "Explains MIA ROC-AUC, nearest-neighbor DCR, attribute inference, "
                "and DP-VAE accountant verification boundaries."
            ),
            example_question="What does my MIA ROC-AUC mean and is this run differentially private?",
        ),
        CopilotCapability(
            agent="utility",
            name="Utility (TSTR/TRTR) Agent",
            description=(
                "Compares Train-on-Synthetic-Test-on-Real (TSTR) against TRTR "
                "for classification and regression tasks."
            ),
            example_question="Why is my TSTR utility score lower than TRTR?",
        ),
        CopilotCapability(
            agent="recommendation",
            name="Recommendation & Planning Agent",
            description=(
                "Combines deterministic diagnostics with LLM reasoning to suggest "
                "comparable next experiments."
            ),
            example_question="My fidelity is high but utility is low. What should I do next?",
        ),
    ]


@router.post("/copilot/chat", response_model=CopilotChatResponse)
def chat_with_copilot(
    payload: CopilotChatRequest,
    x_organization_id: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> CopilotChatResponse:
    resolved_org_id = payload.organization_id
    if resolved_org_id is None and x_organization_id:
        resolved_org_id = x_organization_id  # type: ignore[assignment]

    if (
        payload.synthesis_run_id is not None
        or payload.dp_run_id is not None
        or payload.dataset_id is not None
    ) and resolved_org_id is None:
        raise HTTPException(
            status_code=400,
            detail="organization_id is required when querying experiment context",
        )

    if resolved_org_id is not None:
        org = db.get(Organization, resolved_org_id)
        if org is None:
            raise HTTPException(status_code=404, detail="Organization not found")

    try:
        state = invoke_copilot(
            question=payload.question.strip(),
            organization_id=str(resolved_org_id) if resolved_org_id else None,
            synthesis_run_id=(
                str(payload.synthesis_run_id) if payload.synthesis_run_id else None
            ),
            dp_run_id=str(payload.dp_run_id) if payload.dp_run_id else None,
            dataset_id=str(payload.dataset_id) if payload.dataset_id else None,
            intent=payload.intent,
        )
    except HTTPException:
        raise
    except TimeoutError:
        raise HTTPException(
            status_code=504,
            detail="Local LLM request timed out",
        )
    except (ConnectionError, OSError):
        raise HTTPException(
            status_code=503,
            detail="Local LLM (Ollama) is currently unavailable",
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Copilot returned an invalid response: {exc}",
        )
    except Exception as exc:
        msg = str(exc).lower()
        if "timeout" in msg or "timed out" in msg:
            raise HTTPException(status_code=504, detail="Local LLM request timed out")
        if "connect" in msg or "refused" in msg:
            raise HTTPException(
                status_code=503,
                detail="Local LLM (Ollama) is currently unavailable",
            )
        raise HTTPException(status_code=502, detail="Copilot execution failed")

    ctx = state.get("experiment_context") or {}
    exp = ctx.get("experiment") or {}
    sources: dict[str, Any] = {}
    if ctx:
        sources = {
            "synthesis_run_id": exp.get("synthesis_run_id"),
            "dp_run_id": exp.get("dp_run_id"),
            "dataset_id": exp.get("dataset_id"),
            "dataset_name": exp.get("dataset_name"),
            "dataset_version": exp.get("dataset_version"),
            "algorithm": exp.get("algorithm"),
            "fidelity_run_id": (ctx.get("fidelity") or {}).get("evaluation_run_id"),
            "utility_run_id": (ctx.get("utility") or {}).get("utility_evaluation_run_id"),
            "privacy_run_id": (ctx.get("privacy") or {}).get("privacy_evaluation_run_id"),
        }

    return CopilotChatResponse(
        answer=state["answer"],
        agent=state.get("intent") or "general",
        context_used=bool(ctx),
        sources=sources,
        warnings=ctx.get("warnings") or [],
    )
