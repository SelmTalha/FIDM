"""Data types for adaptive streams (HLS and MPEG-DASH)."""

from __future__ import annotations

from dataclasses import dataclass, field

HLS = "hls"
DASH = "dash"
YTDLP = "ytdlp"
STREAM_KINDS = (HLS, DASH, YTDLP)

AUDIO_ONLY = "audio"  # quality id of the "audio only" choice


class StreamError(ValueError):
    """The stream cannot be downloaded; the message is shown to the user."""


class ProtectedStreamError(StreamError):
    """DRM-protected (encrypted with a licence system): never downloaded."""


class LiveStreamError(StreamError):
    pass


@dataclass(frozen=True)
class ByteRange:
    start: int
    length: int

    @property
    def header(self) -> str:
        return f"bytes={self.start}-{self.start + self.length - 1}"


@dataclass(frozen=True)
class Resource:
    """One file (or byte range of a file) to fetch."""

    url: str
    byte_range: ByteRange | None = None


@dataclass(frozen=True)
class HlsKey:
    """HLS AES-128 transport encryption: the key is served to every player
    (no licence system), and FFmpeg decrypts it while joining."""

    uri: str
    iv: str | None  # "0x..." as written in the playlist, or None


@dataclass(frozen=True)
class MediaSegment:
    resource: Resource
    duration: float = 0.0
    sequence: int = 0
    key: HlsKey | None = None
    init: Resource | None = None  # fMP4 initialisation section (EXT-X-MAP)
    discontinuity: bool = False


@dataclass
class Track:
    """One playable rendition: a video (possibly with sound) or an audio track."""

    kind: str  # "video", "audio" or "muxed" (video and sound in one)
    bandwidth: int = 0
    width: int | None = None
    height: int | None = None
    codecs: str = ""
    language: str | None = None
    name: str | None = None
    playlist_url: str | None = None  # HLS media playlist
    audio_group: str | None = None  # HLS: which audio group goes with this video
    segments: list[MediaSegment] = field(default_factory=list)  # DASH: known from the MPD
    init: Resource | None = None  # DASH initialisation segment
    protected: bool = False
    mime_type: str = ""

    @property
    def has_video(self) -> bool:
        return self.kind in ("video", "muxed")


@dataclass(frozen=True)
class Quality:
    """One choice offered to the user: exactly what the source provides."""

    id: str
    label: str
    height: int | None
    width: int | None
    bandwidth: int
    codecs: str
    estimated_size: int | None = None

    def to_dict(self) -> dict:
        return {"id": self.id, "label": self.label, "height": self.height, "width": self.width,
                "bandwidth": self.bandwidth, "codecs": self.codecs, "size": self.estimated_size}


@dataclass
class StreamInfo:
    kind: str  # HLS or DASH
    manifest_url: str
    tracks: list[Track]
    duration: float | None = None
    live: bool = False

    @property
    def video_tracks(self) -> list[Track]:
        return [t for t in self.tracks if t.has_video]

    @property
    def audio_tracks(self) -> list[Track]:
        return [t for t in self.tracks if t.kind == "audio"]
