"""Assistant conversation request contracts."""

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictBool


class ChatCreate(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    title: str = Field(
        default="New conversation",
        min_length=1,
        max_length=120,
        strict=True,
    )

    repository_id: UUID | None = None


class ChatRename(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    title: str = Field(
        min_length=1,
        max_length=120,
        strict=True,
    )


class ChatAsk(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    question: str = Field(
        min_length=2,
        max_length=500,
        strict=True,
    )

    allow_cloud: StrictBool = False
