from collections import OrderedDict, deque
from threading import Lock
from time import monotonic

from fastapi import HTTPException


class RateLimiter:
    def __init__(self, max_keys: int = 2048):
        self.events = OrderedDict()
        self.lock = Lock()
        self.max_keys = max_keys

    def check(
        self,
        key: str,
        limit: int = 10,
        window: int = 60,
    ):
        now = monotonic()

        with self.lock:
            if key not in self.events:
                if len(self.events) >= self.max_keys:
                    self.events.popitem(last=False)

                self.events[key] = deque()

            events = self.events[key]
            self.events.move_to_end(key)

            while events and events[0] <= now - window:
                events.popleft()

            if len(events) >= limit:
                raise HTTPException(
                    status_code=429,
                    detail="Too many requests",
                    headers={"Retry-After": str(window)},
                )

            events.append(now)


auth_limiter = RateLimiter()
repository_import_limiter = RateLimiter()
