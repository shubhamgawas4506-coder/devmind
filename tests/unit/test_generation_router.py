import pytest

from backend.ai.providers.contracts import (
    GenerationRequest,
    GenerationResult,
    ProviderError,
)
from backend.ai.providers.health import ProviderHealth
from backend.ai.providers.router import (
    GenerationRouter,
    RoutingError,
)
from backend.core.config import Settings


def config(**updates):
    values = {
        "secret_key": "x" * 40,
        "ai_provider": "auto",
        "groq_enabled": True,
        "groq_api_key": "test-groq-key",
        "groq_model": "openai/gpt-oss-120b",
        "openai_enabled": True,
        "openai_model": "openai/gpt-oss-120b",
        "gemini_api_key": "test-gemini-key",
        "gemini_model": "test-gemini",
        "mistral_enabled": False,
        "mistral_api_key": "test-mistral-key",
        "mistral_model": "mistral-small-latest",
        "ollama_enabled": True,
        "ollama_model": "qwen2.5:1.5b",
        "hf_enabled": True,
        "hf_token": "test-hf-token",
        "hf_model": "test/model",
    }

    values.update(updates)

    return Settings(_env_file=None, **values)


def request():
    return GenerationRequest(
        prompt="Explain binary search.",
        max_tokens=64,
    )


def response(provider, model="test-model"):
    return GenerationResult(
        provider=provider,
        model=model,
        text="Binary search halves the search range.",
        duration_ms=100,
        input_tokens=10,
        output_tokens=12,
    )


def test_auto_priority_and_deduplication():
    router = GenerationRouter(config())

    candidates = router.candidates(allow_cloud=True)

    assert [entry.id for entry in candidates] == ["groq", "gemini"]


def test_distinct_groq_models():
    router = GenerationRouter(
        config(
            openai_model="openai/gpt-oss-20b",
        )
    )

    assert [entry.id for entry in router.candidates(allow_cloud=True)] == [
        "groq",
        "openai",
        "gemini",
    ]


def test_cloud_requires_consent():
    router = GenerationRouter(config())

    with pytest.raises(RoutingError) as caught:
        router.generate(request())

    assert caught.value.code == "no_eligible_provider"


def test_explicit_cloud_requires_consent():
    router = GenerationRouter(config())

    assert router.candidates("gemini") == []


def test_static_does_not_generate():
    router = GenerationRouter(config())

    assert router.candidates("static", allow_cloud=True) == []


def test_explicit_disabled_provider():
    router = GenerationRouter(config())

    assert router.candidates("mistral", allow_cloud=True) == []


def test_explicit_local_without_cloud_consent():
    router = GenerationRouter(
        config(),
        local_generate=lambda req, cfg: response("ollama"),
    )

    result = router.generate(
        request(),
        preferred="ollama",
    )

    assert result.result.provider == "ollama"


def test_success_no_fallback():
    calls = []

    def generate(provider, req, cfg):
        calls.append(provider)
        return response(provider)

    router = GenerationRouter(config(), cloud_generate=generate)

    result = router.generate(request(), allow_cloud=True)

    assert calls == ["groq"]
    assert result.fallback_used is False
    assert result.attempts[0].status == "success"


@pytest.mark.parametrize(
    "code",
    [
        "timeout",
        "network_error",
        "rate_limited",
        "billing_required",
        "authentication_failed",
        "access_denied",
        "provider_unavailable",
        "invalid_response",
        "empty_response",
    ],
)
def test_eligible_fallback(code):
    calls = []

    def generate(provider, req, cfg):
        calls.append(provider)

        if provider == "groq":
            raise ProviderError(provider, code, True)

        return response(provider)

    router = GenerationRouter(config(), cloud_generate=generate)

    result = router.generate(request(), allow_cloud=True)

    assert calls == ["groq", "gemini"]
    assert result.result.provider == "gemini"
    assert result.fallback_used is True
    assert result.attempts[0].error == code


@pytest.mark.parametrize(
    "code",
    [
        "response_blocked",
        "output_truncated",
        "invalid_provider_request",
        "input_limit_exceeded",
    ],
)
def test_non_fallback_errors(code):
    calls = []

    def generate(provider, req, cfg):
        calls.append(provider)
        raise ProviderError(provider, code)

    router = GenerationRouter(config(), cloud_generate=generate)

    with pytest.raises(RoutingError) as caught:
        router.generate(request(), allow_cloud=True)

    assert caught.value.code == code
    assert calls == ["groq"]


def test_explicit_provider_no_fallback():
    calls = []

    def generate(provider, req, cfg):
        calls.append(provider)
        raise ProviderError(provider, "timeout", True)

    router = GenerationRouter(config(), cloud_generate=generate)

    with pytest.raises(RoutingError):
        router.generate(
            request(),
            preferred="gemini",
            allow_cloud=True,
        )

    assert calls == ["gemini"]


def test_shared_account_failure_skips_alias():
    calls = []

    def generate(provider, req, cfg):
        calls.append(provider)

        if provider == "groq":
            raise ProviderError(provider, "billing_required")

        return response(provider)

    router = GenerationRouter(
        config(openai_model="openai/gpt-oss-20b"),
        cloud_generate=generate,
    )

    result = router.generate(request(), allow_cloud=True)

    assert calls == ["groq", "gemini"]

    assert result.attempts[1].error == ("shared_provider_unavailable")


def test_all_providers_fail():
    def generate(provider, req, cfg):
        raise ProviderError(provider, "timeout", True)

    router = GenerationRouter(config(), cloud_generate=generate)

    with pytest.raises(RoutingError) as caught:
        router.generate(request(), allow_cloud=True)

    assert caught.value.code == "providers_exhausted"
    assert len(caught.value.attempts) == 2


def test_circuit_opens_after_transient_failures():
    health = ProviderHealth(clock=lambda: 100)
    key = ("groq", "model")

    health.failure(key, "timeout", True)

    assert health.acquire(key)

    health.failure(key, "timeout", True)

    assert not health.acquire(key)
    assert health.snapshot(key)["status"] == "circuit_open"


def test_rate_limit_cooldown():
    health = ProviderHealth(clock=lambda: 100)
    key = ("groq", "model")

    health.failure(key, "rate_limited", True)

    assert health.snapshot(key)["cooldown_seconds"] == 60
    assert not health.acquire(key)


def test_billing_cooldown():
    health = ProviderHealth(clock=lambda: 100)
    key = ("mistral", "model")

    health.failure(key, "billing_required")

    assert health.snapshot(key)["cooldown_seconds"] == 900


def test_half_open_single_probe_and_recovery():
    now = [100.0]
    health = ProviderHealth(clock=lambda: now[0])
    key = ("groq", "model")

    health.failure(key, "rate_limited", True)

    assert not health.acquire(key)

    now[0] += 61

    assert health.snapshot(key)["status"] == "half_open"
    assert health.acquire(key)
    assert not health.acquire(key)

    health.success(key, 120)

    assert health.acquire(key)
    assert health.snapshot(key)["status"] == "healthy"
    assert health.snapshot(key)["last_error"] is None


def test_latency_tracking():
    health = ProviderHealth()
    key = ("groq", "model")

    health.success(key, 100)
    health.success(key, 200)

    state = health.snapshot(key)

    assert state["successes"] == 2
    assert state["last_latency_ms"] == 200
    assert state["average_latency_ms"] == 120


def test_open_circuit_skips_primary():
    calls = []

    def generate(provider, req, cfg):
        calls.append(provider)
        return response(provider)

    router = GenerationRouter(config(), cloud_generate=generate)

    router.health.failure(
        ("groq", "openai/gpt-oss-120b"),
        "rate_limited",
        True,
    )

    result = router.generate(request(), allow_cloud=True)

    assert calls == ["gemini"]
    assert result.attempts[0].status == "skipped"


def test_health_does_not_expose_credentials():
    router = GenerationRouter(config())

    snapshot = str(router.health_snapshot())

    assert "test-groq-key" not in snapshot
    assert "test-gemini-key" not in snapshot
    assert "test-mistral-key" not in snapshot


def test_aliases_share_health():
    router = GenerationRouter(config())

    router.health.success(
        ("groq", "openai/gpt-oss-120b"),
        100,
    )

    snapshot = router.health_snapshot()

    assert snapshot["groq"] == snapshot["openai"]


def test_router_rejects_invalid_provider():
    router = GenerationRouter(config())

    with pytest.raises(RoutingError):
        router.candidates("unknown")


def test_request_validation_before_network():
    def generate(provider, req, cfg):
        pytest.fail("Network must not be called")

    router = GenerationRouter(config(), cloud_generate=generate)

    with pytest.raises(ProviderError):
        router.generate(
            GenerationRequest(prompt=" "),
            allow_cloud=True,
        )


def test_router_capacity():
    router = GenerationRouter(config())

    assert router._slots.acquire(blocking=False)
    assert router._slots.acquire(blocking=False)

    try:
        with pytest.raises(RoutingError) as caught:
            router.generate(
                request(),
                allow_cloud=True,
            )

        assert caught.value.code == "router_busy"

    finally:
        router._slots.release()
        router._slots.release()


def test_slot_released_after_unexpected_failure():
    def generate(provider, req, cfg):
        raise RuntimeError("Unexpected internal failure")

    router = GenerationRouter(config(), cloud_generate=generate)

    with pytest.raises(RuntimeError):
        router.generate(
            request(),
            allow_cloud=True,
        )

    assert router._slots.acquire(blocking=False)
    assert router._slots.acquire(blocking=False)

    router._slots.release()
    router._slots.release()


def test_routing_budget_limits_fallback():
    now = [100.0]
    calls = []

    def generate(provider, req, cfg):
        calls.append(provider)
        now[0] += 181
        raise ProviderError(provider, "timeout", True)

    router = GenerationRouter(
        config(),
        cloud_generate=generate,
        clock=lambda: now[0],
    )

    with pytest.raises(RoutingError) as caught:
        router.generate(
            request(),
            allow_cloud=True,
        )

    assert caught.value.code == "routing_budget_exhausted"
    assert calls == ["groq"]


def test_maximum_attempts():
    calls = []

    def generate(provider, req, cfg):
        calls.append(provider)
        raise ProviderError(provider, "timeout", True)

    router = GenerationRouter(
        config(
            openai_model="openai/gpt-oss-20b",
            mistral_enabled=True,
        ),
        cloud_generate=generate,
    )

    with pytest.raises(RoutingError):
        router.generate(
            request(),
            allow_cloud=True,
        )

    assert len(calls) == 3
