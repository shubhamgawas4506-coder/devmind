"""Bounded HTTP transport for cloud AI providers."""

import json

import httpx

from backend.ai.providers.contracts import ProviderError

MAX_RESPONSE_BYTES = 2 * 1024 * 1024


def classify_status(provider, status):
    if status == 401:
        return ProviderError(provider, "authentication_failed")

    if status == 402:
        return ProviderError(provider, "billing_required")

    if status == 403:
        return ProviderError(provider, "access_denied")

    if status == 404:
        return ProviderError(provider, "model_or_endpoint_unavailable")

    if status == 429:
        return ProviderError(provider, "rate_limited", True)

    if status in {408, 504}:
        return ProviderError(provider, "timeout", True)

    if status >= 500:
        return ProviderError(provider, "provider_unavailable", True)

    if status in {400, 422}:
        return ProviderError(provider, "invalid_provider_request")

    return ProviderError(provider, "unexpected_http_status")


def post_json(
    provider,
    url,
    headers,
    payload,
    timeout,
    *,
    transport=None,
):
    try:
        with httpx.Client(
            timeout=httpx.Timeout(
                float(timeout),
                connect=min(float(timeout), 10.0),
            ),
            follow_redirects=False,
            trust_env=False,
            transport=transport,
        ) as client:
            with client.stream(
                "POST",
                url,
                headers={
                    "Accept": "application/json",
                    "Accept-Encoding": "identity",
                    **headers,
                },
                json=payload,
            ) as response:
                if response.status_code != 200:
                    raise classify_status(
                        provider,
                        response.status_code,
                    )

                content = bytearray()

                for chunk in response.iter_bytes(chunk_size=65536):
                    if len(content) + len(chunk) > MAX_RESPONSE_BYTES:
                        raise ProviderError(
                            provider,
                            "response_limit_exceeded",
                        )

                    content.extend(chunk)

    except httpx.TimeoutException:
        raise ProviderError(provider, "timeout", True) from None

    except httpx.RequestError:
        raise ProviderError(provider, "network_error", True) from None

    try:
        result = json.loads(content)
    except (ValueError, UnicodeError):
        raise ProviderError(provider, "invalid_response") from None

    if not isinstance(result, (dict, list)):
        raise ProviderError(provider, "invalid_response")

    return result
