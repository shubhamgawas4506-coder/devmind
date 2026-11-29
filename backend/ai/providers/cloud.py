"""Real Gemini, Mistral, Groq and GPT-OSS adapters."""

import re
from time import perf_counter

from backend.ai.providers.contracts import (
    GenerationRequest,
    GenerationResult,
    ProviderError,
)
from backend.ai.providers.registry import provider_statuses
from backend.ai.providers.transport import post_json
from backend.core.config import Settings

CLOUD_PROVIDERS = {"gemini", "mistral", "groq", "openai"}

MISTRAL_URL = "https://api.mistral.ai/v1/chat/completions"
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta"


def token_count(value):
    if type(value) is int and value >= 0:
        return value

    return None


def validate_request(provider, request, config):
    if len(request.prompt) + len(request.system_prompt) > config.ai_max_input_chars:
        raise ProviderError(provider, "input_limit_exceeded")

    if request.max_tokens > config.ai_max_output_tokens:
        raise ProviderError(provider, "output_limit_exceeded")

    if not request.prompt.strip():
        raise ProviderError(provider, "empty_prompt")


def configured_provider(provider, config):
    if provider not in CLOUD_PROVIDERS:
        raise ProviderError(provider, "unsupported_provider")

    entry = next(item for item in provider_statuses(config) if item.id == provider)

    if not entry.enabled:
        raise ProviderError(provider, "provider_disabled")

    if not entry.configured:
        raise ProviderError(provider, "provider_not_configured")

    return entry


def parse_chat_response(provider, data):
    if not isinstance(data, dict):
        raise ProviderError(provider, "invalid_response")

    try:
        choice = data["choices"][0]
        message = choice["message"]
        text = message["content"]
        finish_reason = choice.get("finish_reason")

    except (KeyError, IndexError, TypeError, AttributeError):
        raise ProviderError(provider, "invalid_response") from None

    if finish_reason == "content_filter":
        raise ProviderError(provider, "response_blocked")

    if finish_reason == "length":
        raise ProviderError(provider, "output_truncated")

    if not isinstance(text, str) or not text.strip():
        raise ProviderError(provider, "empty_response")

    usage = data.get("usage")

    if not isinstance(usage, dict):
        usage = {}

    return (
        text.strip(),
        token_count(usage.get("prompt_tokens")),
        token_count(usage.get("completion_tokens")),
    )


def parse_gemini_response(data):
    if not isinstance(data, dict):
        raise ProviderError("gemini", "invalid_response")

    feedback = data.get("promptFeedback")

    if isinstance(feedback, dict) and feedback.get("blockReason"):
        raise ProviderError("gemini", "response_blocked")

    try:
        candidate = data["candidates"][0]
        reason = candidate.get("finishReason")

        if reason in {
            "SAFETY",
            "RECITATION",
            "BLOCKLIST",
            "PROHIBITED_CONTENT",
            "SPII",
        }:
            raise ProviderError("gemini", "response_blocked")

        if reason == "MAX_TOKENS":
            raise ProviderError("gemini", "output_truncated")

        parts = candidate["content"]["parts"]

        if not isinstance(parts, list):
            raise TypeError

        text = "\n".join(
            part["text"]
            for part in parts
            if isinstance(part, dict)
            and isinstance(part.get("text"), str)
            and not part.get("thought", False)
        ).strip()

    except (KeyError, IndexError, TypeError, AttributeError):
        raise ProviderError("gemini", "invalid_response") from None

    if not text:
        raise ProviderError("gemini", "empty_response")

    usage = data.get("usageMetadata")

    if not isinstance(usage, dict):
        usage = {}

    return (
        text,
        token_count(usage.get("promptTokenCount")),
        token_count(usage.get("candidatesTokenCount")),
    )


def generate_cloud(
    provider: str,
    request: GenerationRequest,
    config: Settings,
    *,
    transport=None,
) -> GenerationResult:
    entry = configured_provider(provider, config)
    validate_request(provider, request, config)

    model = entry.model.strip()
    start = perf_counter()

    if provider == "gemini":
        model_id = model.removeprefix("models/")

        if not re.fullmatch(r"[A-Za-z0-9_.-]+", model_id):
            raise ProviderError(provider, "invalid_model")

        url = f"{GEMINI_BASE}/models/{model_id}:generateContent"

        headers = {
            "x-goog-api-key": config.gemini_api_key.get_secret_value(),
        }

        payload = {
            "contents": [
                {
                    "role": "user",
                    "parts": [{"text": request.prompt}],
                }
            ],
            "generationConfig": {
                "temperature": request.temperature,
                "maxOutputTokens": request.max_tokens,
            },
        }

        if request.system_prompt:
            payload["systemInstruction"] = {"parts": [{"text": request.system_prompt}]}

        data = post_json(
            provider,
            url,
            headers,
            payload,
            config.ai_timeout_seconds,
            transport=transport,
        )

        text, input_tokens, output_tokens = parse_gemini_response(data)

    else:
        if provider == "mistral":
            url = MISTRAL_URL
            key = config.mistral_api_key.get_secret_value()
        else:
            url = GROQ_URL
            key = config.groq_api_key.get_secret_value()

        messages = []

        if request.system_prompt:
            messages.append(
                {
                    "role": "system",
                    "content": request.system_prompt,
                }
            )

        messages.append(
            {
                "role": "user",
                "content": request.prompt,
            }
        )

        payload = {
            "model": model,
            "messages": messages,
            "temperature": request.temperature,
            "stream": False,
        }

        if provider == "mistral":
            payload["max_tokens"] = request.max_tokens
        else:
            payload["max_completion_tokens"] = request.max_tokens

        data = post_json(
            provider,
            url,
            {"Authorization": f"Bearer {key}"},
            payload,
            config.ai_timeout_seconds,
            transport=transport,
        )

        text, input_tokens, output_tokens = parse_chat_response(provider, data)

    return GenerationResult(
        provider=provider,
        model=model,
        text=text,
        duration_ms=round((perf_counter() - start) * 1000),
        input_tokens=input_tokens,
        output_tokens=output_tokens,
    )
