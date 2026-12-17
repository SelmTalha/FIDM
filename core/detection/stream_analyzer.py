"""Answering "which qualities does this video have?" for the browser.

The extension sends the stream manifests the page loaded (the player often
loads the main playlist and one or more quality playlists); FIDM reads them
the way the player did (same cookies, browser identity and Referer) and
returns the one with the most qualities. Nothing is downloaded here.
"""

from __future__ import annotations

import logging

import httpx

from core.streaming import manifest, quality, size_probe
from core.streaming.models import LiveStreamError, ProtectedStreamError, StreamError, StreamInfo
from core.streaming.ytdlp import analyze_youtube, is_youtube_url

log = logging.getLogger(__name__)


def request_headers(page_url: str | None, cookies: str | None, user_agent: str | None) -> dict[str, str]:
    headers = {}
    if page_url:
        headers["Referer"] = page_url
    if cookies:
        headers["Cookie"] = cookies
    if user_agent:
        headers["User-Agent"] = user_agent
    return headers


def analyze_streams(urls: list[str] | tuple[str, ...], headers: dict[str, str]) -> dict:
    """A reply for the extension: the best manifest's qualities, or why not."""
    yt_url = next((u for u in urls if is_youtube_url(u)), None)
    if yt_url is None and headers.get("Referer") and is_youtube_url(headers["Referer"]):
        yt_url = headers["Referer"]
    if yt_url is not None:
        try:
            return analyze_youtube(yt_url, headers)
        except ProtectedStreamError as exc:
            return {"ok": False, "code": "drm", "error": str(exc)}
        except LiveStreamError as exc:
            return {"ok": False, "code": "live", "error": str(exc)}
        except StreamError as exc:
            log.info("YouTube stream %s: %s", yt_url, exc)
            return {"ok": False, "code": "youtube_failed", "error": str(exc)}

    best: StreamInfo | None = None
    errors: list[StreamError] = []
    sizes: dict[int, int] = {}
    with httpx.Client(follow_redirects=True, timeout=manifest.TIMEOUT) as client:
        for url in urls:
            try:
                info = manifest.analyze(url, headers, client)
            except StreamError as exc:
                log.info("Stream %s: %s", url, exc)
                errors.append(exc)
                continue
            if best is None or len(quality.qualities(info)) > len(quality.qualities(best)):
                best = info
        if best is not None:
            # Real sizes from a few segments: manifests' BANDWIDTH can be far off.
            sizes = size_probe.measure(best, quality.offered_tracks(best), headers, client)
    if best is None:
        protected = next((e for e in errors if isinstance(e, ProtectedStreamError)), None)
        live = next((e for e in errors if isinstance(e, LiveStreamError)), None)
        error = protected or live or (errors[0] if errors else StreamError("No video stream was found."))
        code = "drm" if protected else ("live" if live else "no_stream")
        return {"ok": False, "code": code, "error": str(error)}
    return {"ok": True, "url": best.manifest_url, "stream": best.kind, "duration": best.duration,
            "qualities": [q.to_dict() for q in quality.qualities(best, sizes)]}
