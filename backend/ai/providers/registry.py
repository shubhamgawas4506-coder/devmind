"""Provider configuration without exposing credentials."""

from dataclasses import asdict

from backend.ai.providers.contracts import ProviderStatus
from backend.core.config import Settings


def _base_provider_statuses(config: Settings) -> list[ProviderStatus]:
    groq_key = bool(config.groq_api_key.get_secret_value().strip())

    entries = [
        (
            "gemini",
            "Gemini",
            "cloud",
            config.gemini_model,
            bool(config.gemini_api_key.get_secret_value().strip()),
            True,
            "generation",
        ),
        (
            "mistral",
            "Mistral",
            "cloud",
            config.mistral_model,
            bool(config.mistral_api_key.get_secret_value().strip()),
            True,
            "generation",
        ),
        (
            "groq",
            "Groq",
            "cloud",
            config.groq_model,
            groq_key,
            config.groq_enabled,
            "generation",
        ),
        (
            "openai",
            "OpenAI GPT-OSS",
            "cloud_via_groq",
            config.openai_model,
            groq_key,
            config.openai_enabled,
            "generation",
        ),
        (
            "ollama",
            "Ollama",
            "local",
            config.ollama_model,
            bool(config.ollama_base_url.strip()),
            config.ollama_enabled,
            "generation",
        ),
        (
            "huggingface",
            "Hugging Face",
            "cloud",
            config.hf_model,
            bool(config.hf_token.get_secret_value().strip()),
            config.hf_enabled,
            "embeddings",
        ),
    ]

    result = []

    for pid, name, kind, model, credential, enabled, capability in entries:
        configured = credential and bool(model.strip())

        status = (
            "disabled"
            if not enabled
            else "not_configured"
            if not configured
            else "not_verified"
        )

        result.append(
            ProviderStatus(
                id=pid,
                name=name,
                type=kind,
                model=model,
                configured=configured,
                enabled=enabled,
                status=status,
                capability=capability,
            )
        )

    return result


def public_provider_statuses(config: Settings) -> list[dict]:
    return [asdict(provider) for provider in provider_statuses(config)]


def generation_candidates(config: Settings) -> list[str]:
    available = {
        item.id
        for item in provider_statuses(config)
        if item.enabled and item.configured and item.capability == "generation"
    }

    if config.ai_provider == "static":
        return []

    if config.ai_provider != "auto":
        return [config.ai_provider] if config.ai_provider in available else []

    priority = [
        "groq",
        "openai",
        "gemini",
        "mistral",
        "ollama",
    ]

    return [provider for provider in priority if provider in available]


def provider_statuses(config):
    from dataclasses import replace

    entries = _base_provider_statuses(config)
    result = []

    for entry in entries:
        if entry.id == "mistral" and not config.mistral_enabled:
            entry = replace(
                entry,
                enabled=False,
                status="disabled",
            )

        if entry.id == "huggingface" and config.hf_local_enabled:
            root = config.hf_local_model_dir

            configured = all(
                (root / name).is_file() for name in ("model.onnx", "tokenizer.json")
            )

            entry = replace(
                entry,
                type="local",
                model="sentence-transformers/all-MiniLM-L6-v2",
                configured=configured,
                enabled=True,
                status=("not_verified" if configured else "not_configured"),
            )

        result.append(entry)

    return result
