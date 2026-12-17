"""HLS playlist parsing (RFC 8216).

``parse_master`` reads a multivariant ("master") playlist into tracks;
``parse_media`` reads a media playlist into segments. Encryption is checked
here: AES-128 transport encryption is allowed (its key is served to every
player and FFmpeg decrypts it), but SAMPLE-AES and any key format other than
"identity" belong to DRM systems (FairPlay, Widevine, PlayReady) and are
refused with ProtectedStreamError.
"""

from __future__ import annotations

import re
from urllib.parse import urljoin

from core.streaming.models import (
    HLS,
    ByteRange,
    HlsKey,
    LiveStreamError,
    MediaSegment,
    ProtectedStreamError,
    Resource,
    StreamError,
    StreamInfo,
    Track,
)

_ATTR = re.compile(r'([A-Z0-9-]+)=("[^"]*"|[^,]*)')
PROTECTED = "This video is protected by DRM. FIDM does not download protected media."


def is_hls(text: str) -> bool:
    return text.lstrip("﻿ \t\r\n").startswith("#EXTM3U")


def parse_attributes(text: str) -> dict[str, str]:
    return {name: value[1:-1] if value.startswith('"') else value
            for name, value in _ATTR.findall(text)}


def _lines(text: str) -> list[str]:
    if not is_hls(text):
        raise StreamError("This is not an HLS playlist.")
    return [line.strip() for line in text.splitlines() if line.strip()]


def is_master(text: str) -> bool:
    return "#EXT-X-STREAM-INF" in text


def _check_key(attrs: dict[str, str]) -> bool:
    """True if the key needs decrypting; raises for DRM."""
    method = attrs.get("METHOD", "NONE").upper()
    key_format = attrs.get("KEYFORMAT", "identity")
    if method == "NONE":
        return False
    if method != "AES-128" or key_format.lower() != "identity":
        raise ProtectedStreamError(PROTECTED)
    if not attrs.get("URI"):
        raise StreamError("The stream is encrypted but names no key.")
    return True


def parse_master(text: str, base_url: str) -> StreamInfo:
    lines = _lines(text)
    tracks: list[Track] = []
    audio: dict[tuple[str, str], Track] = {}
    pending: dict[str, str] | None = None
    for line in lines:
        if line.startswith("#EXT-X-SESSION-KEY:"):
            _check_key(parse_attributes(line.split(":", 1)[1]))
        elif line.startswith("#EXT-X-MEDIA:"):
            attrs = parse_attributes(line.split(":", 1)[1])
            if attrs.get("TYPE") == "AUDIO" and attrs.get("URI"):
                key = (attrs.get("GROUP-ID", ""), attrs["URI"])
                if key not in audio:
                    audio[key] = Track(kind="audio", language=attrs.get("LANGUAGE"),
                                       name=attrs.get("NAME"), audio_group=attrs.get("GROUP-ID"),
                                       playlist_url=urljoin(base_url, attrs["URI"]),
                                       codecs="")
        elif line.startswith("#EXT-X-STREAM-INF:"):
            pending = parse_attributes(line.split(":", 1)[1])
        elif line.startswith("#"):
            continue
        elif pending is not None:
            width = height = None
            match = re.fullmatch(r"(\d+)x(\d+)", pending.get("RESOLUTION", ""))
            if match:
                width, height = int(match.group(1)), int(match.group(2))
            codecs = pending.get("CODECS", "")
            audio_only = height is None and codecs and not _has_video_codec(codecs)
            tracks.append(Track(
                kind="audio" if audio_only else ("video" if pending.get("AUDIO") else "muxed"),
                bandwidth=int(pending.get("AVERAGE-BANDWIDTH") or pending.get("BANDWIDTH") or 0),
                width=width, height=height, codecs=codecs,
                playlist_url=urljoin(base_url, line), audio_group=pending.get("AUDIO"),
            ))
            pending = None
    # A video that names an audio group whose renditions all lack a URI
    # carries its own sound.
    groups = {track.audio_group for track in audio.values()}
    for track in tracks:
        if track.kind == "video" and track.audio_group not in groups:
            track.kind = "muxed"
    # Audio bandwidth is not in the playlist; codecs come from the videos.
    for track in audio.values():
        track.codecs = next((_audio_codec(t.codecs) for t in tracks
                             if t.audio_group == track.audio_group and _audio_codec(t.codecs)), "")
    if not tracks:
        raise StreamError("The playlist lists no video.")
    return StreamInfo(kind=HLS, manifest_url=base_url, tracks=tracks + list(audio.values()))


def _has_video_codec(codecs: str) -> bool:
    return any(c.strip().split(".")[0] in ("avc1", "avc3", "hvc1", "hev1", "vp09", "av01", "dvh1", "dvhe")
               for c in codecs.split(","))


def _audio_codec(codecs: str) -> str:
    for codec in codecs.split(","):
        if codec.strip().split(".")[0] in ("mp4a", "ac-3", "ec-3", "opus", "fLaC", "alac"):
            return codec.strip()
    return ""


def single_rendition(text: str, url: str) -> StreamInfo:
    """A media playlist opened directly: one quality, whatever it is."""
    segments, live = parse_media(text, url, allow_live=True)
    if live:
        raise LiveStreamError("Live streams cannot be downloaded yet.")
    track = Track(kind="muxed", playlist_url=url, segments=segments)
    return StreamInfo(kind=HLS, manifest_url=url, tracks=[track],
                      duration=sum(s.duration for s in segments))


def parse_media(text: str, base_url: str, allow_live: bool = False) -> tuple[list[MediaSegment], bool]:
    """Segments of a media playlist, and whether it is live (no ENDLIST)."""
    lines = _lines(text)
    segments: list[MediaSegment] = []
    sequence = 0
    key: HlsKey | None = None
    init: Resource | None = None
    duration = 0.0
    byte_range: ByteRange | None = None
    next_offset: dict[str, int] = {}
    discontinuity = False
    ended = False
    vod = False
    for line in lines:
        if line.startswith("#EXT-X-MEDIA-SEQUENCE:"):
            sequence = int(line.split(":", 1)[1] or 0)
        elif line.startswith("#EXT-X-PLAYLIST-TYPE:"):
            vod = line.split(":", 1)[1].strip().upper() == "VOD"
        elif line.startswith("#EXT-X-ENDLIST"):
            ended = True
        elif line.startswith("#EXT-X-KEY:"):
            attrs = parse_attributes(line.split(":", 1)[1])
            key = HlsKey(urljoin(base_url, attrs["URI"]), attrs.get("IV")) if _check_key(attrs) else None
        elif line.startswith("#EXT-X-MAP:"):
            attrs = parse_attributes(line.split(":", 1)[1])
            map_range = None
            if attrs.get("BYTERANGE"):
                length, _, start = attrs["BYTERANGE"].partition("@")
                map_range = ByteRange(int(start or 0), int(length))
            init = Resource(urljoin(base_url, attrs["URI"]), map_range)
        elif line.startswith("#EXTINF:"):
            value = line.split(":", 1)[1].split(",", 1)[0]
            duration = float(value or 0)
        elif line.startswith("#EXT-X-BYTERANGE:"):
            length, _, start = line.split(":", 1)[1].partition("@")
            byte_range = ByteRange(int(start) if start else -1, int(length))
        elif line.startswith("#EXT-X-DISCONTINUITY") and not line.startswith("#EXT-X-DISCONTINUITY-"):
            discontinuity = True
        elif line.startswith("#"):
            continue
        else:
            url = urljoin(base_url, line)
            if byte_range is not None and byte_range.start < 0:
                # "length" without "@offset": continues where the last range ended
                byte_range = ByteRange(next_offset.get(url, 0), byte_range.length)
            if byte_range is not None:
                next_offset[url] = byte_range.start + byte_range.length
            segments.append(MediaSegment(Resource(url, byte_range), duration, sequence, key, init,
                                         discontinuity))
            sequence += 1
            duration = 0.0
            byte_range = None
            discontinuity = False
    live = not ended and not vod
    if live and not allow_live:
        raise LiveStreamError("Live streams cannot be downloaded yet.")
    if not segments:
        raise StreamError("The playlist has no segments.")
    return segments, live
