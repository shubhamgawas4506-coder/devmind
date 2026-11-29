from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

Role = Literal["owner", "admin", "member", "viewer"]
AssignableRole = Literal["admin", "member", "viewer"]


class WorkspaceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=2, max_length=120)
    description: str = Field(default="", max_length=2000)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str):
        value = value.strip()

        if len(value) < 2:
            raise ValueError("Workspace name is too short")

        return value


class WorkspaceUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=2000)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value):
        if value is None:
            return value

        value = value.strip()

        if len(value) < 2:
            raise ValueError("Workspace name is too short")

        return value


class WorkspaceResponse(BaseModel):
    id: UUID
    name: str
    description: str
    created_by: UUID
    created_at: datetime
    updated_at: datetime
    role: Role


class MemberCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    role: AssignableRole = "member"


class MemberUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: AssignableRole


class MemberResponse(BaseModel):
    user_id: UUID
    email: EmailStr
    display_name: str
    role: Role
    created_at: datetime
