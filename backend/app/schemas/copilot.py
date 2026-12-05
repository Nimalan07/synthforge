import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field


class CopilotChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    organization_id: uuid.UUID | None = None
    synthesis_run_id: uuid.UUID | None = None
    dp_run_id: uuid.UUID | None = None
    dataset_id: uuid.UUID | None = None
    intent: Literal["fidelity", "privacy", "utility", "recommendation"] | None = None


class CopilotChatResponse(BaseModel):
    answer: str
    agent: str
    context_used: bool
    sources: dict[str, Any] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)


class CopilotHealthResponse(BaseModel):
    status: str
    ollama: str
    model: str
    model_available: bool
    graph_ready: bool


class CopilotCapability(BaseModel):
    agent: str
    name: str
    description: str
    example_question: str
