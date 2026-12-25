import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


class CopilotChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)

    @field_validator("question")
    @classmethod
    def reject_null_bytes(cls, v: str) -> str:
        if "\x00" in v:
            raise ValueError("Null bytes are not allowed in question")
        return v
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
    demo_mode: bool = False


class CopilotCapability(BaseModel):
    agent: str
    name: str
    description: str
    example_question: str
