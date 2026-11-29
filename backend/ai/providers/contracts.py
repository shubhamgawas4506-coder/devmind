"""Shared contracts for AI provider integrations."""

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ProviderName = Literal["gemini", "mistral", "groq", "openai", "ollama", "huggingface"]


class GenerationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    prompt: str = Field(min_length=1, max_length=100000)
    system_prompt: str = Field(default="", max_length=16000)
    max_tokens: int = Field(default=1024, ge=1, le=8192)
    temperature: float = Field(default=0.2, ge=0, le=1)


class GenerationResult(BaseModel):
    provider: ProviderName
    model: str
    text: str
    duration_ms: int = Field(ge=0)
    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)


@dataclass(frozen=True)
class ProviderStatus:
    id: str
    name: str
    type: str
    model: str
    configured: bool
    enabled: bool
    status: str
    capability: str


class ProviderError(Exception):
    """Sanitized provider failure."""

    def __init__(
        self,
        provider: str,
        code: str,
        retryable: bool = False,
    ):
        self.provider = provider
        self.code = code
        self.retryable = retryable

        super().__init__(f"{provider}: {code}")
