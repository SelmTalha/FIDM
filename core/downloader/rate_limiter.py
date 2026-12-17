"""Shared async token-bucket bandwidth limiter for all active transfers."""

from __future__ import annotations

import asyncio
import time


class RateLimiter:
    """Limits aggregate transfer throughput in bytes per second (0 = unlimited)."""

    def __init__(self, bytes_per_second: int = 0) -> None:
        self._limit = max(0, int(bytes_per_second))
        self._tokens = float(self._limit)
        self._last = time.monotonic()

    @property
    def limit(self) -> int:
        return self._limit

    def set_limit(self, bytes_per_second: int) -> None:
        self._limit = max(0, int(bytes_per_second))
        self._last = time.monotonic()
        self._tokens = min(self._tokens, float(self._limit)) if self._limit > 0 else 0.0

    async def consume(self, n: int) -> None:
        """Wait if necessary so average throughput stays within the limit."""
        limit = self._limit
        if limit <= 0 or n <= 0:
            return
        now = time.monotonic()
        elapsed = max(0.0, now - self._last)
        self._last = now
        # Cap burst to 1 second of tokens so idle time doesn't allow huge spikes.
        self._tokens = min(float(limit), self._tokens + elapsed * limit)
        self._tokens -= n
        if self._tokens < 0.0:
            delay = -self._tokens / limit
            await asyncio.sleep(delay)
