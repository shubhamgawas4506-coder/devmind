"""Explicit-consent AI routing with bounded fallback."""

from threading import BoundedSemaphore
from time import monotonic

from pydantic import BaseModel, ConfigDict

from backend.ai.providers.cloud import (
    generate_cloud,
    validate_request,
)
from backend.ai.providers.contracts import (
    GenerationRequest,
    GenerationResult,
    ProviderError,
)
from backend.ai.providers.health import ProviderHealth
from backend.ai.providers.ollama import generate_local
from backend.ai.providers.registry import provider_statuses
from backend.core.config import Settings

MAX_ATTEMPTS = 3
ROUTING_BUDGET_SECONDS = 180

FALLBACK_CODES = {
    "authentication_failed",
    "billing_required",
    "access_denied",
    "model_or_endpoint_unavailable",
    "rate_limited",
    "timeout",
    "network_error",
    "provider_unavailable",
    "invalid_response",
    "empty_response",
    "invalid_model",
    "response_limit_exceeded",
    "unexpected_http_status",
}

GENERATION_PROVIDERS = {
    "groq",
    "openai",
    "gemini",
    "mistral",
    "ollama",
}

PRIORITY = (
    "groq",
    "openai",
    "gemini",
    "mistral",
)


class RoutingAttempt(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: str
    status: str
    error: str | None = None
    duration_ms: int | None = None


class RoutedGeneration(BaseModel):
    result: GenerationResult
    attempts: list[RoutingAttempt]
    fallback_used: bool


class RoutingError(ProviderError):
    def __init__(self, code, attempts=None):
        super().__init__("router", code)
        self.attempts = list(attempts or [])


class GenerationRouter:
    def __init__(
        self,
        config: Settings,
        *,
        cloud_generate=generate_cloud,
        local_generate=generate_local,
        clock=monotonic,
    ):
        self.config = config
        self._cloud_generate = cloud_generate
        self._local_generate = local_generate
        self._clock = clock

        self.health = ProviderHealth(clock)

        # Limit simultaneous inference requests on
        # resource-constrained development machines.
        self._slots = BoundedSemaphore(2)

    def _key(self, provider, model):
        # GPT-OSS and Groq share the same API account.
        family = "groq" if provider in {"groq", "openai"} else provider

        return family, model.strip()

    def candidates(self, preferred=None, *, allow_cloud=False):
        preferred = self.config.ai_provider if preferred is None else preferred

        if preferred not in GENERATION_PROVIDERS | {"auto", "static"}:
            raise RoutingError("unsupported_provider")

        if preferred == "static":
            return []

        entries = {
            item.id: item
            for item in provider_statuses(self.config)
            if item.enabled and item.configured and item.capability == "generation"
        }

        if preferred == "auto":
            order = PRIORITY
        else:
            order = (preferred,)

        result = []
        seen = set()

        for provider in order:
            entry = entries.get(provider)

            if entry is None:
                continue

            if provider != "ollama" and not allow_cloud:
                continue

            key = self._key(provider, entry.model)

            if key in seen:
                continue

            seen.add(key)
            result.append(entry)

        return result

    def generate(
        self,
        request: GenerationRequest,
        *,
        preferred=None,
        allow_cloud=False,
    ) -> RoutedGeneration:

        validate_request(
            "router",
            request,
            self.config,
        )

        candidates = self.candidates(
            preferred,
            allow_cloud=allow_cloud,
        )

        if not candidates:
            raise RoutingError("no_eligible_provider")

        if not self._slots.acquire(blocking=False):
            raise RoutingError("router_busy")

        try:
            return self._generate(
                request,
                candidates,
            )
        finally:
            self._slots.release()

    def _generate(self, request, candidates):
        attempts = []
        calls = 0
        blocked_families = set()

        deadline = self._clock() + ROUTING_BUDGET_SECONDS

        for entry in candidates:
            if calls >= MAX_ATTEMPTS:
                break

            remaining = deadline - self._clock()

            if remaining < 1:
                raise RoutingError(
                    "routing_budget_exhausted",
                    attempts,
                )

            provider = entry.id
            key = self._key(provider, entry.model)

            if key[0] in blocked_families:
                attempts.append(
                    RoutingAttempt(
                        provider=provider,
                        status="skipped",
                        error="shared_provider_unavailable",
                    )
                )
                continue

            if not self.health.acquire(key):
                attempts.append(
                    RoutingAttempt(
                        provider=provider,
                        status="skipped",
                        error="circuit_open",
                    )
                )
                continue

            calls += 1
            started = self._clock()

            config = self.config.model_copy(
                update={
                    "ai_timeout_seconds": min(
                        self.config.ai_timeout_seconds,
                        remaining,
                    ),
                }
            )

            try:
                if provider == "ollama":
                    result = self._local_generate(
                        request,
                        config,
                    )
                else:
                    result = self._cloud_generate(
                        provider,
                        request,
                        config,
                    )

                self.health.success(
                    key,
                    result.duration_ms,
                )

                attempts.append(
                    RoutingAttempt(
                        provider=provider,
                        status="success",
                        duration_ms=result.duration_ms,
                    )
                )

                return RoutedGeneration(
                    result=result,
                    attempts=attempts,
                    fallback_used=len(attempts) > 1,
                )

            except ProviderError as error:
                self.health.failure(
                    key,
                    error.code,
                    error.retryable,
                )

                attempts.append(
                    RoutingAttempt(
                        provider=provider,
                        status="failed",
                        error=error.code,
                        duration_ms=round((self._clock() - started) * 1000),
                    )
                )

                if error.code in {
                    "authentication_failed",
                    "billing_required",
                    "access_denied",
                    "rate_limited",
                }:
                    blocked_families.add(key[0])

                # Do not bypass provider safety refusals,
                # invalid input, or output truncation.
                if error.code not in FALLBACK_CODES:
                    raise RoutingError(
                        error.code,
                        attempts,
                    ) from None

            finally:
                self.health.release(key)

        raise RoutingError(
            "providers_exhausted",
            attempts,
        )

    def health_snapshot(self):
        return {
            entry.id: self.health.snapshot(self._key(entry.id, entry.model))
            for entry in provider_statuses(self.config)
            if entry.capability == "generation"
        }
