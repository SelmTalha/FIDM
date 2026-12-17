"""Measuring how big each quality of a stream really is.

A manifest's BANDWIDTH is only what the site claims, and some sites write
numbers that are far off (hundreds of Mbit/s for an 816p video), which made
the quality menu show sizes such as "~92 GB". Here a few real segments of
each rendition are asked for their size (HEAD, or a one-byte range request),
and the rendition's size is that measured rate times its duration. Nothing
is downloaded beyond those headers.

If a rendition cannot be measured, the manifest's figure is used only when it
is plausible for that resolution; otherwise no size is shown rather than a
wrong one.
"""

from __future__ import annotations

import logging
import re
from concurrent.futures import ThreadPoolExecutor

import httpx

from core.streaming import hls
from core.streaming.models import MediaSegment, StreamError, StreamInfo, Track

log = logging.getLogger(__name__)

SAMPLES = 3  # segments measured per rendition
MAX_WORKERS = 8
PROBE_TIMEOUT = httpx.Timeout(8.0, connect=6.0)
_CONTENT_RANGE_TOTAL = re.compile(r"/\s*(\d+)\s*$")

# The highest believable average bitrate (bit/s) at 1080p; scaled by pixel
# count for other heights. Real streams stay well below it (Blu-ray ~40 Mbit/s).
_MAX_BPS_1080 = 40_000_000


def plausible_bandwidth(bandwidth: int, height: int | None) -> bool:
    if bandwidth <= 0:
        return False
    scale = max(1.0, ((height or 1080) / 1080) ** 2)
    return bandwidth <= _MAX_BPS_1080 * scale


def _segment_bytes(client: httpx.Client, segment: MediaSegment, headers: dict[str, str]) -> int | None:
    resource = segment.resource
    if resource.byte_range is not None:
        return resource.byte_range.length
    try:
        response = client.head(resource.url, headers=headers, timeout=PROBE_TIMEOUT)
        length = response.headers.get("Content-Length")
        if response.status_code < 400 and length and length.isdigit() and int(length) > 0:
            return int(length)
        ranged = {**headers, "Range": "bytes=0-0"}
        with client.stream("GET", resource.url, headers=ranged, timeout=PROBE_TIMEOUT) as response:
            if response.status_code == 206:
                match = _CONTENT_RANGE_TOTAL.search(response.headers.get("Content-Range", ""))
                if match:
                    return int(match.group(1))
            length = response.headers.get("Content-Length")
            if response.status_code == 200 and length and length.isdigit():
                return int(length)
    except httpx.HTTPError as exc:
        log.debug("Size probe %s: %s", resource.url, exc)
    return None


def _samples(segments: list[MediaSegment]) -> list[MediaSegment]:
    usable = [s for s in segments if s.duration > 0]
    if len(usable) <= SAMPLES:
        return usable
    # Spread over the video (the first segments are often short intros).
    step = len(usable) / (SAMPLES + 1)
    return [usable[int(step * (i + 1))] for i in range(SAMPLES)]


def measure_track(client: httpx.Client, track: Track, headers: dict[str, str]) -> int | None:
    """The rendition's size in bytes, measured from real segments."""
    if not track.segments and track.playlist_url:
        try:
            response = client.get(track.playlist_url, headers=headers, timeout=PROBE_TIMEOUT)
            if response.status_code >= 400:
                return None
            track.segments, _ = hls.parse_media(response.content.decode("utf-8-sig", "replace"),
                                                str(response.url))
        except (httpx.HTTPError, StreamError, ValueError) as exc:
            log.debug("Size probe playlist %s: %s", track.playlist_url, exc)
            return None
    segments = track.segments
    total_duration = sum(s.duration for s in segments)
    if not segments or total_duration <= 0:
        return None
    if all(s.resource.byte_range is not None for s in segments):
        return sum(s.resource.byte_range.length for s in segments)  # exact
    measured_bytes = 0
    measured_seconds = 0.0
    for segment in _samples(segments):
        size = _segment_bytes(client, segment, headers)
        if size:
            measured_bytes += size
            measured_seconds += segment.duration
    if measured_bytes <= 0 or measured_seconds <= 0:
        return None
    return int(measured_bytes / measured_seconds * total_duration)


def measure(info: StreamInfo, tracks: list[Track], headers: dict[str, str],
            client: httpx.Client) -> dict[int, int]:
    """Measured sizes, keyed by ``id(track)``, for the given renditions."""
    unique = list({id(t): t for t in tracks}.values())
    if not unique:
        return {}
    with ThreadPoolExecutor(max_workers=min(MAX_WORKERS, len(unique)),
                            thread_name_prefix="fidm-size") as pool:
        results = list(pool.map(lambda t: measure_track(client, t, headers), unique))
    return {id(t): size for t, size in zip(unique, results) if size}
