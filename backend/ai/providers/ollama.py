"""Resource-conscious local AI inference."""

import re
from time import perf_counter
from urllib.parse import urlsplit

from backend.ai.providers.cloud import (
    token_count,
    validate_request,
)
from backend.ai.providers.contracts import (
    GenerationRequest,
    GenerationResult,
    ProviderError,
)
from backend.ai.providers.local_resources import LOCAL_SLOTS
from backend.ai.providers.transport import post_json
from backend.core.config import Settings

MAX_LOCAL_INPUT_CHARS = 6000
MAX_LOCAL_OUTPUT_TOKENS = 512
LOCAL_CONTEXT_TOKENS = 2048


def local_endpoint(base_url):
    try:
        url = urlsplit(base_url)

        valid = (
            url.scheme == "http"
            and url.hostname in {"localhost", "127.0.0.1", "::1"}
            and url.port == 11434
            and not url.username
            and not url.password
            and url.path in {"", "/"}
            and not url.query
            and not url.fragment
        )

    except ValueError:
        valid = False

    if not valid:
        raise ProviderError("ollama", "invalid_local_endpoint")

    # Use the numeric loopback address rather than DNS.
    host = "[::1]" if url.hostname == "::1" else "127.0.0.1"

    return f"http://{host}:11434/api/chat"


def generate_local(
    request: GenerationRequest,
    config: Settings,
    *,
    transport=None,
) -> GenerationResult:

    provider = "ollama"

    if not config.ollama_enabled:
        raise ProviderError(provider, "provider_disabled")

    validate_request(provider, request, config)

    model = config.ollama_model.strip()

    if not re.fullmatch(r"[A-Za-z0-9_.:/-]{1,200}", model):
        raise ProviderError(provider, "invalid_model")

    if len(request.prompt) + len(request.system_prompt) > MAX_LOCAL_INPUT_CHARS:
        raise ProviderError(provider, "local_input_limit_exceeded")

    if request.max_tokens > MAX_LOCAL_OUTPUT_TOKENS:
        raise ProviderError(provider, "local_output_limit_exceeded")

    endpoint = local_endpoint(config.ollama_base_url)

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
        "stream": False,
        "keep_alive": 0,
        "options": {
            "temperature": request.temperature,
            "num_ctx": LOCAL_CONTEXT_TOKENS,
            "num_predict": request.max_tokens,
            "num_thread": 2,
        },
    }

    if not LOCAL_SLOTS.acquire(blocking=False):
        raise ProviderError(provider, "local_busy", True)

    start = perf_counter()

    try:
        data = post_json(
            provider,
            endpoint,
            {},
            payload,
            config.ai_timeout_seconds,
            transport=transport,
        )

        if not isinstance(data, dict):
            raise ProviderError(provider, "invalid_response")

        if data.get("done") is not True:
            raise ProviderError(provider, "incomplete_response")

        if data.get("done_reason") == "length":
            raise ProviderError(provider, "output_truncated")

        message = data.get("message")

        if not isinstance(message, dict):
            raise ProviderError(provider, "invalid_response")

        text = message.get("content")

        if not isinstance(text, str) or not text.strip():
            raise ProviderError(provider, "empty_response")

        return GenerationResult(
            provider=provider,
            model=model,
            text=text.strip(),
            duration_ms=round((perf_counter() - start) * 1000),
            input_tokens=token_count(data.get("prompt_eval_count")),
            output_tokens=token_count(data.get("eval_count")),
        )

    finally:
        LOCAL_SLOTS.release()
