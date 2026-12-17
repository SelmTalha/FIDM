"""Shared HTTP client and per-server connection limits.

All transfers share one httpx.AsyncClient (connection pooling, keep-alive).
Each host gets a connection budget. When a server answers 429 / 503 to an
extra connection, its budget shrinks for the rest of the session: more
connections are never assumed to be faster.
"""

from __future__ import annotations

import asyncio
import logging
from collections import defaultdict

import httpx

from core import __version__

log = logging.getLogger(__name__)

USER_AGENT = f"Mozilla/5.0 (Windows NT 10.0; Win64; x64) FIDM/{__version__}"
DEFAULT_HOST_LIMIT = 16
TIMEOUT = httpx.Timeout(connect=15.0, read=30.0, write=30.0, pool=60.0)


class ConnectionManager:
    """Must be used from a single asyncio event loop (the engine's)."""

    def __init__(self, host_limit: int = DEFAULT_HOST_LIMIT) -> None:
        self._client: httpx.AsyncClient | None = None
        self._default_limit = host_limit
        self._limits: dict[str, int] = {}
        self._active: dict[str, int] = defaultdict(int)
        self._released: asyncio.Condition | None = None

    @property
    def client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                follow_redirects=True,
                timeout=TIMEOUT,
                headers={"User-Agent": USER_AGENT, "Accept-Encoding": "identity"},
                limits=httpx.Limits(max_connections=128, max_keepalive_connections=32),
            )
        return self._client

    def _condition(self) -> asyncio.Condition:
        if self._released is None:
            self._released = asyncio.Condition()
        return self._released

    def limit(self, host: str) -> int:
        return self._limits.get(host, self._default_limit)

    def active(self, host: str) -> int:
        return self._active[host]

    def try_acquire(self, host: str) -> bool:
        """Take a connection slot for ``host`` if one is free right now."""
        if self._active[host] < self.limit(host):
            self._active[host] += 1
            return True
        return False

    async def acquire(self, host: str) -> None:
        """Wait until a connection slot for ``host`` is free and take it."""
        condition = self._condition()
        async with condition:
            await condition.wait_for(lambda: self._active[host] < self.limit(host))
            self._active[host] += 1

    async def release(self, host: str) -> None:
        self._active[host] = max(0, self._active[host] - 1)
        condition = self._condition()
        async with condition:
            condition.notify_all()

    def reduce_limit(self, host: str) -> None:
        """The server refused a connection: allow fewer from now on."""
        new_limit = max(1, min(self.limit(host), self._active[host]) - 1)
        if new_limit < self.limit(host):
            log.info("Server %s limits connections; using at most %d", host, new_limit)
        self._limits[host] = new_limit

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None
