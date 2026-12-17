"""Fetching a manifest and turning it into a StreamInfo.

``analyze`` (blocking, used for the quality list) and ``load`` (async, used
by the download engine) share the parsing; both fill the segments of HLS
media playlists they need.
"""

from __future__ import annotations

from typing import Awaitable, Callable

import httpx

from core.streaming import dash, hls
from core.streaming.models import StreamError, StreamInfo, Track

MAX_MANIFEST_BYTES = 16 * 1024 * 1024
TIMEOUT = httpx.Timeout(20.0, connect=10.0)
MANIFEST_TYPES = ("mpegurl", "dash+xml")


def looks_like_manifest(url: str, content_type: str | None = None) -> bool:
    path = url.split("?", 1)[0].split("#", 1)[0].lower()
    if path.endswith((".m3u8", ".m3u", ".mpd")):
        return True
    return bool(content_type) and any(t in content_type.lower() for t in MANIFEST_TYPES)


def parse(text: str, url: str) -> StreamInfo:
    """A manifest's tracks; HLS media playlists are read later."""
    if hls.is_hls(text):
        if hls.is_master(text):
            return hls.parse_master(text, url)
        return hls.single_rendition(text, url)
    if dash.is_dash(text):
        return dash.parse_mpd(text, url)
    raise StreamError("The address is not a video stream (HLS or DASH).")


def _decode(response: httpx.Response) -> str:
    if response.status_code >= 400:
        raise StreamError(f"The stream's playlist could not be loaded (HTTP {response.status_code}).")
    content = response.content
    if len(content) > MAX_MANIFEST_BYTES:
        raise StreamError("The stream's playlist is too large.")
    return content.decode("utf-8-sig", "replace")


def _fill_hls(track: Track, text: str, url: str) -> None:
    track.segments, _ = hls.parse_media(text, url)


def _duration(info: StreamInfo, track: Track) -> None:
    if track.segments and not info.duration:
        info.duration = sum(s.duration for s in track.segments)


# -- blocking (quality list) -------------------------------------------------

def analyze(url: str, headers: dict[str, str] | None = None,
            client: httpx.Client | None = None) -> StreamInfo:
    """Fetch and parse a manifest, checking the best rendition for DRM and
    live status (one more request for HLS)."""
    owned = client is None
    client = client or httpx.Client(follow_redirects=True, timeout=TIMEOUT)
    try:
        response = client.get(url, headers=headers or {})
        info = parse(_decode(response), str(response.url))
        if info.kind == hls.HLS:
            best = max(info.video_tracks, key=lambda t: ((t.height or 0), t.bandwidth), default=None)
            if best is not None and best.playlist_url and not best.segments:
                media = client.get(best.playlist_url, headers=headers or {})
                _fill_hls(best, _decode(media), str(media.url))
            if best is not None:
                _duration(info, best)
        return info
    except httpx.HTTPError as exc:
        raise StreamError(f"The stream's playlist could not be loaded: {exc}") from exc
    finally:
        if owned:
            client.close()


# -- async (download engine) -------------------------------------------------

Fetch = Callable[[str], Awaitable[tuple[str, str]]]


def fetcher(client: httpx.AsyncClient, headers: dict[str, str]) -> Fetch:
    async def fetch(url: str) -> tuple[str, str]:
        response = await client.get(url, headers=headers, follow_redirects=True)
        return _decode(response), str(response.url)
    return fetch


async def load(fetch: Fetch, url: str) -> StreamInfo:
    text, final = await fetch(url)
    return parse(text, final)


async def load_segments(fetch: Fetch, info: StreamInfo, *tracks: Track | None) -> None:
    for track in tracks:
        if track is not None and track.playlist_url and not track.segments:
            text, final = await fetch(track.playlist_url)
            _fill_hls(track, text, final)
            _duration(info, track)
