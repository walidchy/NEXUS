"""A limit on how fast requests may arrive, per caller."""

import time
from collections.abc import Callable


class RateLimiter:
    """A token bucket: short bursts pass, a loop does not."""

    def __init__(
        self, per_second: float, burst: int, clock: Callable[[], float] = time.monotonic, callers: int = 4096
    ) -> None:
        self._rate, self._burst, self._clock = per_second, float(burst), clock
        self._buckets: dict[str, tuple[float, float]] = {}
        self._callers = callers

    def allow(self, caller: str) -> bool:
        moment = self._clock()
        if caller not in self._buckets and len(self._buckets) >= self._callers:
            # Somebody who invents callers must not fill the memory. Everyone starts again.
            self._buckets.clear()
        tokens, last = self._buckets.get(caller, (self._burst, moment))
        tokens = min(self._burst, tokens + (moment - last) * self._rate)
        allowed = tokens >= 1
        self._buckets[caller] = (tokens - 1 if allowed else tokens, moment)
        return allowed
