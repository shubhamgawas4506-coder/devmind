"""Shared AI runtime for authenticated requests."""

from backend.ai.providers.contracts import GenerationRequest
from backend.ai.providers.embeddings import (
    EmbeddingRequest,
    embed_configured,
)
from backend.ai.providers.registry import public_provider_statuses
from backend.ai.providers.router import GenerationRouter
from backend.core.config import settings

generation_router = GenerationRouter(settings)


def provider_dashboard():
    providers = public_provider_statuses(settings)
    health = generation_router.health_snapshot()

    for provider in providers:
        provider["runtime"] = (
            health.get(provider["id"])
            if provider["enabled"] and provider["configured"]
            else None
        )

    return {
        "preferred_provider": settings.ai_provider,
        "providers": providers,
        "health_scope": "current_server_process",
        "cloud_consent_required": True,
    }


def generate(payload):
    request = GenerationRequest(
        prompt=payload.prompt,
        system_prompt=payload.system_prompt,
        max_tokens=payload.max_tokens,
        temperature=payload.temperature,
    )

    return generation_router.generate(
        request,
        preferred=payload.preferred,
        allow_cloud=payload.allow_cloud,
    )


def embeddings(payload):
    return embed_configured(
        EmbeddingRequest(texts=payload.texts),
        settings,
        allow_cloud=payload.allow_cloud,
    )
