"""Thread-safe, process-local provider health tracking."""

from dataclasses import dataclass
from threading import Lock
from time import monotonic


@dataclass
class HealthState:
    successes: int = 0
    failures: int = 0
    consecutive_failures: int = 0
    last_error: str | None = None
    last_latency_ms: int | None = None
    average_latency_ms: float | None = None
    blocked_until: float = 0.0
    probe_active: bool = False


class ProviderHealth:
    def __init__(self, clock=monotonic):
        self._clock = clock
        self._lock = Lock()
        self._states = {}

    def _state(self, key):
        return self._states.setdefault(key, HealthState())

    def acquire(self, key):
        with self._lock:
            state = self._state(key)

            if state.blocked_until > self._clock():
                return False

            if state.blocked_until:
                if state.probe_active:
                    return False

                state.probe_active = True

            return True

    def release(self, key):
        with self._lock:
            self._state(key).probe_active = False

    def success(self, key, latency_ms):
        with self._lock:
            state = self._state(key)

            state.successes += 1
            state.consecutive_failures = 0
            state.last_error = None
            state.last_latency_ms = latency_ms

            previous = state.average_latency_ms

            state.average_latency_ms = (
                float(latency_ms)
                if previous is None
                else previous * 0.8 + latency_ms * 0.2
            )

            state.blocked_until = 0.0
            state.probe_active = False

    def failure(self, key, code, retryable=False):
        with self._lock:
            state = self._state(key)

            state.failures += 1
            state.last_error = code

            cooldown = 0

            if code in {
                "authentication_failed",
                "billing_required",
                "access_denied",
                "model_or_endpoint_unavailable",
                "invalid_model",
            }:
                cooldown = 900

            elif code == "rate_limited":
                cooldown = 60

            elif retryable and code != "local_busy":
                state.consecutive_failures += 1

                if state.consecutive_failures >= 2:
                    cooldown = 30

            if state.probe_active and retryable:
                cooldown = max(cooldown, 30)

            if cooldown:
                state.blocked_until = self._clock() + cooldown

            state.probe_active = False

    def snapshot(self, key):
        with self._lock:
            state = self._state(key)

            remaining = max(
                0.0,
                state.blocked_until - self._clock(),
            )

            if remaining:
                status = "circuit_open"
            elif state.blocked_until:
                status = "half_open"
            elif state.last_error:
                status = "degraded"
            elif state.successes:
                status = "healthy"
            else:
                status = "not_verified"

            return {
                "status": status,
                "successes": state.successes,
                "failures": state.failures,
                "consecutive_failures": (state.consecutive_failures),
                "last_error": state.last_error,
                "last_latency_ms": state.last_latency_ms,
                "average_latency_ms": (
                    round(state.average_latency_ms, 2)
                    if state.average_latency_ms is not None
                    else None
                ),
                "cooldown_seconds": round(remaining, 2),
            }
