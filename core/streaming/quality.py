"""The quality list offered to the user, and picking the tracks for a choice.

Only what the source really has is offered: one entry per video height the
manifest lists (720p, 816p, 1080p, 2160p ...), never an invented one.
"""

from __future__ import annotations

from core.streaming.models import AUDIO_ONLY, Quality, StreamInfo, Track
from core.streaming.size_probe import plausible_bandwidth

# For two renditions of the same height, the more widely playable codec wins.
_CODEC_RANK = {"avc1": 4, "avc3": 4, "hvc1": 3, "hev1": 3, "vp09": 2, "vp9": 2, "av01": 1}


def _rank(track: Track) -> tuple[int, int, int]:
    """Most widely playable first: H.264 over newer codecs, AAC sound over
    AC-3 / E-AC-3 (HLS often lists each quality once per sound format)."""
    codecs = [c.strip().split(".")[0] for c in track.codecs.split(",")] if track.codecs else []
    video = next((_CODEC_RANK[c] for c in codecs if c in _CODEC_RANK), 0)
    sound = [c for c in codecs if c in ("mp4a", "ac-3", "ec-3", "opus", "fLaC", "alac")]
    aac = 1 if not sound or "mp4a" in sound else 0
    return video, aac, track.bandwidth


def height_label(height: int | None) -> str:
    if not height:
        return "Original"
    label = f"{height}p"
    if height >= 4320:
        label += " (8K)"
    elif height >= 2160:
        label += " (4K)"
    elif height >= 1440:
        label += " (2K)"
    return label


def _best_audio(info: StreamInfo, video: Track | None) -> Track | None:
    audio = info.audio_tracks
    if video is not None and video.audio_group:
        grouped = [t for t in audio if t.audio_group == video.audio_group]
        return grouped[0] if grouped else None  # HLS lists the default rendition first
    if video is not None and video.kind == "muxed":
        return None
    return max(audio, key=lambda t: t.bandwidth, default=None)


def _by_height(info: StreamInfo) -> dict[int | None, Track]:
    best: dict[int | None, Track] = {}
    for track in info.video_tracks:
        current = best.get(track.height)
        if current is None or _rank(track) > _rank(current):
            best[track.height] = track
    return best


def _size(track: Track | None, info: StreamInfo, sizes: dict[int, int]) -> int | None:
    """Measured size if known; else the manifest's estimate when believable."""
    if track is None:
        return 0
    if id(track) in sizes:
        return sizes[id(track)]
    if not info.duration or not plausible_bandwidth(track.bandwidth, track.height):
        return None
    return int(track.bandwidth * info.duration / 8)


def offered_tracks(info: StreamInfo) -> list[Track]:
    """Every rendition the quality list uses (to measure their sizes)."""
    tracks: list[Track] = []
    for track in _by_height(info).values():
        tracks.append(track)
        audio = _best_audio(info, track)
        if audio is not None:
            tracks.append(audio)
    if info.audio_tracks:
        tracks.append(_best_audio(info, None))
    return tracks


def qualities(info: StreamInfo, sizes: dict[int, int] | None = None) -> list[Quality]:
    """``sizes``: measured sizes keyed by ``id(track)`` (see size_probe)."""
    sizes = sizes or {}
    result = []
    for height, track in sorted(_by_height(info).items(), key=lambda kv: kv[0] or 0, reverse=True):
        audio = _best_audio(info, track)
        bandwidth = track.bandwidth + (audio.bandwidth if audio else 0)
        video_size, audio_size = _size(track, info, sizes), _size(audio, info, sizes)
        size = video_size + audio_size if video_size is not None and audio_size is not None else None
        result.append(Quality(id=f"{height}p" if height else "source", label=height_label(height),
                              height=height, width=track.width, bandwidth=bandwidth,
                              codecs=track.codecs, estimated_size=size or None))
    if info.audio_tracks:
        audio = _best_audio(info, None)
        result.append(Quality(id=AUDIO_ONLY, label="Audio only", height=None, width=None,
                              bandwidth=audio.bandwidth, codecs=audio.codecs,
                              estimated_size=_size(audio, info, sizes) or None))
    return result


def select(info: StreamInfo, quality_id: str | None) -> tuple[Track | None, Track | None]:
    """The (video, audio) tracks for a quality id; the best one if unknown."""
    if quality_id == AUDIO_ONLY and info.audio_tracks:
        return None, _best_audio(info, None)
    by_height = _by_height(info)
    if not by_height:
        return None, _best_audio(info, None)
    heights = sorted(by_height, key=lambda h: h or 0, reverse=True)
    wanted: int | None = None
    if quality_id and quality_id.endswith("p") and quality_id[:-1].isdigit():
        wanted = int(quality_id[:-1])
    if wanted is None or wanted in by_height:
        chosen = heights[0] if wanted is None else wanted
    else:
        # The source changed: the best one not above the chosen height.
        lower = [h for h in heights if (h or 0) <= wanted]
        chosen = lower[0] if lower else heights[-1]
    video = by_height[chosen]
    return video, _best_audio(info, video)
