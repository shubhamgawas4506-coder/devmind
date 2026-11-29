"""Bounded, process-local operational telemetry."""

from collections import defaultdict, deque
from math import ceil
from threading import Lock
from time import monotonic, time


class Telemetry:
    def __init__(self, capacity=5000):
        self.started = monotonic()
        self.events = deque(maxlen=capacity)
        self.errors = deque(maxlen=100)
        self.lock = Lock()
        self.total = 0
        self.failures = 0

    def record(self, method, route, status, duration):
        event = {
            "timestamp": time(),
            "method": method,
            "route": route,
            "status": status,
            "duration_ms": round(max(0, duration), 2),
        }

        with self.lock:
            self.total += 1
            self.failures += int(status >= 500)
            self.events.append(event)

            if status >= 400:
                self.errors.append(event)

    def snapshot(self):
        now = time()

        with self.lock:
            events = list(self.events)
            errors = list(self.errors)
            total = self.total
            failures = self.failures

        recent = [item for item in events if item["timestamp"] >= now - 3600]

        durations = sorted(item["duration_ms"] for item in recent)

        count = len(recent)
        server_errors = sum(item["status"] >= 500 for item in recent)
        client_errors = sum(400 <= item["status"] < 500 for item in recent)

        routes = defaultdict(list)

        for item in recent:
            key = item["method"] + " " + item["route"]
            routes[key].append(item["duration_ms"])

        slow = sorted(
            [
                {
                    "endpoint": key,
                    "requests": len(values),
                    "average_ms": round(sum(values) / len(values), 2),
                    "maximum_ms": round(max(values), 2),
                }
                for key, values in routes.items()
            ],
            key=lambda item: item["average_ms"],
            reverse=True,
        )[:10]

        buckets = []

        for index in range(12):
            end = now - (11 - index) * 300
            start = end - 300

            values = [
                item["duration_ms"]
                for item in recent
                if start <= item["timestamp"] < end
            ]

            buckets.append(
                {
                    "timestamp": end,
                    "requests": len(values),
                    "average_ms": (
                        round(sum(values) / len(values), 2) if values else None
                    ),
                }
            )

        return {
            "uptime_seconds": int(monotonic() - self.started),
            "total_requests": total,
            "total_server_errors": failures,
            "window_requests": count,
            "window_server_errors": server_errors,
            "window_client_errors": client_errors,
            "error_rate": (round(server_errors * 100 / count, 2) if count else None),
            "average_ms": (round(sum(durations) / count, 2) if count else None),
            "p95_ms": (durations[ceil(count * 0.95) - 1] if count else None),
            "sample_capacity": self.events.maxlen,
            "sample_truncated": (
                len(events) == self.events.maxlen
                and events[0]["timestamp"] >= now - 3600
            ),
            "history": buckets,
            "slow_endpoints": slow,
            "recent_errors": list(reversed(errors))[:20],
        }


telemetry = Telemetry()
