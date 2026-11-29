from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class MemoryPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    category: Literal["decision", "convention", "issue", "note"]
    title: str = Field(min_length=1, max_length=150, strict=True)
    content: str = Field(min_length=1, max_length=4000, strict=True)
