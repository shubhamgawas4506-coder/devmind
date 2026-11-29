"""Public AI request contracts."""

from typing import Literal

from pydantic import StrictBool

from backend.ai.providers.contracts import GenerationRequest
from backend.ai.providers.embeddings import EmbeddingRequest


class AIGenerationRequest(GenerationRequest):
    preferred: Literal["auto", "groq", "openai", "gemini", "mistral", "ollama"] = "auto"

    allow_cloud: StrictBool = False


class AIEmbeddingRequest(EmbeddingRequest):
    allow_cloud: StrictBool = False
