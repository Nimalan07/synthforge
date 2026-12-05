import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class OrganizationCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    description: str | None = None
    owner_user_id: uuid.UUID | None = None


class OrganizationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    description: str | None
    created_by_user_id: uuid.UUID


class OrganizationMemberCreate(BaseModel):
    user_id: uuid.UUID
    role: Literal["owner", "admin", "member", "viewer"] = "member"


class OrganizationMemberUpdate(BaseModel):
    role: Literal["owner", "admin", "member", "viewer"]


class OrganizationMemberRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    user_id: uuid.UUID
    role: str
