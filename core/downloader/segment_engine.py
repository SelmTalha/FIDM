"""Byte-range transfer of one file over one or more connections.

How a transfer is split (similar to IDM's dynamic segmentation):
the file starts as one segment. Each additional connection takes the
second half of the largest unfinished segment, so work is split where it
is needed and a connection that finishes early helps the slower ones.
Segments are never split below ``min_split`` bytes.

When the server does not support byte ranges, or the size is unknown,
exactly one connection downloads the whole file from the start.
"""

from __future__ import annotations

import asyncio
import email.utils
import logging
import os
import re
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import httpx

from core.downloader.connection_manager import ConnectionManager
from core.downloader.file_naming import filename_from_content_disposition
from core.downloader.resume_manager import ResumeState, Segment

log = logging.getLogger(__name__)

CHUNK_SIZE = 64 * 1024
DEFAULT_MIN_SPLIT = 512 * 1024


# -- errors ----------------------------------------------------------------

class TransferError(Exception):
    """A failure worth retrying (network trouble, server errors)."""

    def __init__(self, message: str, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class ServerBusy(TransferError):
    """HTTP 429 / 503: the server wants fewer requests."""


class PermanentError(TransferError):
    """Retrying will not help (404, 403, unsupported, disk errors...)."""


class ResourceChanged(TransferError):
    """The file on the server is not the one partly downloaded."""


_STATUS_MESSAGES = {
    401: "The server requires a login for this file (HTTP 401).",
    403: "The server denied access to this file (HTTP 403). The link may have expired or need a login.",
    404: "The file was not found on the server (HTTP 404).",
    410: "The file is no longer available on the server (HTTP 410).",
    416: "The server rejected the requested byte range (HTTP 416).",
}


def _retry_after(response: httpx.Response) -> float | None:
    value = response.headers.get("Retry-After")
    if not value:
        return None
    if value.strip().isdigit():
        return min(float(value), 300.0)
    try:
        when = email.utils.parsedate_to_datetime(value)
        return max(0.0, min(when.timestamp() - time.time(), 300.0))
    except (TypeError, ValueError):
        return None


def check_status(response: httpx.Response) -> None:
    code = response.status_code
    if 200 <= code < 300:
        return
    if code in (429, 503):
        raise ServerBusy(f"The server is busy (HTTP {code}).", _retry_after(response))
    if code == 408 or code >= 500:
        raise TransferError(f"Server error (HTTP {code} {response.reason_phrase}).", _retry_after(response))
    raise PermanentError(_STATUS_MESSAGES.get(
        code, f"The server refused the request (HTTP {code} {response.reason_phrase})."))


def describe_network_error(exc: Exception) -> str:
    if isinstance(exc, httpx.ConnectTimeout):
        return "Could not connect to the server (timed out)."
    if isinstance(exc, httpx.ConnectError):
        return "Could not connect to the server."
    if isinstance(exc, httpx.TimeoutException):
        return "The server stopped sending data (timed out)."
    if isinstance(exc, httpx.RemoteProtocolError):
        return "The server closed the connection unexpectedly."
    return f"Network error: {exc.__class__.__name__}."


# -- probing ---------------------------------------------------------------

_CONTENT_RANGE = re.compile(r"bytes\s+(\d+)-(\d+)/(\d+|\*)", re.IGNORECASE)
_CONTENT_RANGE_UNSATISFIED = re.compile(r"bytes\s+\*/(\d+)", re.IGNORECASE)


@dataclass(frozen=True)
class ProbeResult:
    final_url: str
    total_size: int | None
    accept_ranges: bool
    etag: str | None
    last_modified: str | None
    content_type: str | None
    filename: str | None

    @property
    def if_range(self) -> str | None:
        """Validator for If-Range: a strong ETag, else Last-Modified."""
        if self.etag and not self.etag.startswith("W/"):
            return self.etag
        return self.last_modified


async def probe(client: httpx.AsyncClient, url: str, headers: dict[str, str]) -> ProbeResult:
    """Ask for the first byte to learn size, range support and validators."""
    request_headers = dict(headers, Range="bytes=0-0")
    async with client.stream("GET", url, headers=request_headers) as response:
        total: int | None = None
        accept_ranges = False
        if response.status_code == 206:
            match = _CONTENT_RANGE.match(response.headers.get("Content-Range", ""))
            if match and match.group(3) != "*":
                total = int(match.group(3))
                accept_ranges = True
        elif response.status_code == 416:
            match = _CONTENT_RANGE_UNSATISFIED.match(response.headers.get("Content-Range", ""))
            if not match:
                check_status(response)
            total = int(match.group(1))  # usually an empty file
        else:
            check_status(response)
            length = response.headers.get("Content-Length")
            if length and length.isdigit() and "Content-Encoding" not in response.headers:
                total = int(length)
        content_type = response.headers.get("Content-Type")
        return ProbeResult(
            final_url=str(response.url),
            total_size=total,
            accept_ranges=accept_ranges,
            etag=response.headers.get("ETag"),
            last_modified=response.headers.get("Last-Modified"),
            content_type=content_type.split(";", 1)[0].strip() if content_type else None,
            filename=filename_from_content_disposition(response.headers.get("Content-Disposition")),
        )


# -- speed -----------------------------------------------------------------

class SpeedMeter:
    """Bytes per second over a sliding time window."""

    def __init__(self, window: float = 4.0) -> None:
        self._window = window
        self._samples: deque[tuple[float, int]] = deque()
        self._started = time.monotonic()

    def add(self, n_bytes: int, now: float | None = None) -> None:
        self._samples.append((now if now is not None else time.monotonic(), n_bytes))

    def speed(self, now: float | None = None) -> float:
        now = now if now is not None else time.monotonic()
        while self._samples and self._samples[0][0] < now - self._window:
            self._samples.popleft()
        span = min(self._window, now - self._started)
        if span <= 0.2 or not self._samples:
            return 0.0
        return sum(n for _, n in self._samples) / span


# -- the transfer ----------------------------------------------------------

class SegmentedTransfer:
    """Downloads ``state``'s missing bytes into ``part_file``.

    Updates ``state.segments`` in place, so the caller can persist progress
    at any time and resume later.
    """

    def __init__(self, connections: ConnectionManager, *, url: str, part_file: Path,
                 state: ResumeState, max_connections: int, headers: dict[str, str],
                 if_range: str | None, on_bytes: Callable[[int], None],
                 min_split: int = DEFAULT_MIN_SPLIT, rate_limiter=None) -> None:
        self._cm = connections
        self._url = url
        self._host = httpx.URL(url).host
        self._part = part_file
        self.state = state
        self._max_connections = max(1, max_connections)
        self._headers = headers
        self._if_range = if_range
        self._on_bytes = on_bytes
        self._min_split = max(min_split, CHUNK_SIZE)
        self._limiter = rate_limiter
        self._claimed: set[int] = set()
        self._errors: list[BaseException] = []
        self._fatal: BaseException | None = None
        self._tasks: list[asyncio.Task] = []
        self._fh = None
        self.active_connections = 0

    @property
    def ranged(self) -> bool:
        return self.state.accept_ranges and self.state.total_size is not None

    async def run(self) -> None:
        if not self.ranged:
            # Without ranges the only safe way is to start over.
            end = self.state.total_size - 1 if self.state.total_size else -1
            self.state.segments = [Segment(0, end)]
        mode = "r+b" if self._part.exists() and self.ranged else "w+b"
        with open(self._part, mode) as fh:
            self._fh = fh
            if self.ranged:
                fh.seek(0, os.SEEK_END)
                if fh.tell() < self.state.total_size:
                    fh.truncate(self.state.total_size)
            else:
                fh.truncate(0)
            try:
                await self._run_workers()
            finally:
                fh.flush()
                os.fsync(fh.fileno())
                self._fh = None

    async def _run_workers(self) -> None:
        await self._cm.acquire(self._host)
        self._tasks = [asyncio.create_task(self._worker())]
        if self.ranged:
            for _ in range(self._max_connections - 1):
                if not self._has_splittable_work() or not self._cm.try_acquire(self._host):
                    break
                self._tasks.append(asyncio.create_task(self._worker()))
        await asyncio.gather(*self._tasks, return_exceptions=True)

        if self._fatal is not None:
            raise self._fatal
        if all(segment.done for segment in self.state.segments):
            return
        if self._errors:
            # Prefer a non-"busy" error: it explains more.
            errors = [e for e in self._errors if not isinstance(e, ServerBusy)] or self._errors
            raise errors[-1]
        raise TransferError("The download stopped before it was complete.")

    def _has_splittable_work(self) -> bool:
        return any(s.remaining >= 2 * self._min_split for s in self.state.segments if not s.done)

    def _claim(self) -> Segment | None:
        for segment in self.state.segments:
            if not segment.done and id(segment) not in self._claimed:
                self._claimed.add(id(segment))
                return segment
        if not self.ranged:
            return None
        candidates = [s for s in self.state.segments
                      if not s.done and id(s) in self._claimed and s.remaining >= 2 * self._min_split]
        if not candidates:
            return None
        largest = max(candidates, key=lambda s: s.remaining)
        middle = largest.position + largest.remaining // 2
        new = Segment(middle, largest.end)
        largest.end = middle - 1  # its worker stops reading there
        self.state.segments.append(new)
        self._claimed.add(id(new))
        return new

    async def _worker(self) -> None:
        self.active_connections += 1
        try:
            while self._fatal is None:
                segment = self._claim()
                if segment is None:
                    return
                try:
                    await self._fetch(segment)
                finally:
                    self._claimed.discard(id(segment))
        except asyncio.CancelledError:
            raise
        except (PermanentError, ResourceChanged) as exc:
            self._fatal = exc
            for task in self._tasks:
                if task is not asyncio.current_task():
                    task.cancel()
        except ServerBusy as exc:
            if self.active_connections > 1:
                # The server wants fewer connections; the others carry on.
                self._cm.reduce_limit(self._host)
            else:
                self._errors.append(exc)
        except (TransferError, httpx.TransportError) as exc:
            self._errors.append(exc)
        finally:
            self.active_connections -= 1
            await self._cm.release(self._host)

    async def _fetch(self, segment: Segment) -> None:
        headers = dict(self._headers)
        if self.ranged:
            headers["Range"] = f"bytes={segment.position}-{segment.end}"
            if self._if_range:
                headers["If-Range"] = self._if_range
        async with self._cm.client.stream("GET", self._url, headers=headers) as response:
            if self.ranged:
                if response.status_code == 200:
                    raise ResourceChanged(
                        "The server sent the whole file instead of the requested part; "
                        "the file has probably changed on the server.")
                check_status(response)
                match = _CONTENT_RANGE.match(response.headers.get("Content-Range", ""))
                if response.status_code != 206 or not match or int(match.group(1)) != segment.position:
                    raise TransferError("The server answered with a different byte range than requested.")
            else:
                check_status(response)

            async for chunk in response.aiter_raw(CHUNK_SIZE):
                if segment.end >= 0:
                    room = segment.end - segment.position + 1
                    if room <= 0:
                        break  # this segment was split; another worker has the rest
                    if len(chunk) > room:
                        chunk = chunk[:room]
                self._fh.seek(segment.position)
                self._fh.write(chunk)
                segment.downloaded += len(chunk)
                self._on_bytes(len(chunk))
                if self._limiter is not None:
                    await self._limiter.consume(len(chunk))
                if segment.done:
                    break

        if segment.end < 0:
            # Unknown size: the end of the response is the end of the file.
            self.state.total_size = segment.downloaded
            if segment.downloaded == 0:
                self.state.segments.remove(segment)  # empty file: nothing left to do
            else:
                segment.end = segment.position - 1
        elif not segment.done:
            raise TransferError("The connection closed before all data arrived.")
