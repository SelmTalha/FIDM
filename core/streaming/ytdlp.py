"""YouTube (and yt-dlp backed) video analysis and download support.

Uses ``yt-dlp`` to read real available qualities (2160p, 1440p, 1080p, 720p,
audio only, ...) and download/merge tracks with FFmpeg into ``<target>.fidm-stream``.
DRM-protected streams and live streams are refused just like HLS/DASH.
"""

from __future__ import annotations

import asyncio
import logging
import threading
from pathlib import Path
from typing import Callable
from urllib.parse import parse_qs, urlsplit

from core.streaming.models import (
    AUDIO_ONLY,
    YTDLP,
    LiveStreamError,
    ProtectedStreamError,
    Quality,
    StreamError,
)
from core.streaming.quality import height_label
from core.streaming.stream_transfer import parts_dir

log = logging.getLogger(__name__)

_YOUTUBE_HOSTS = frozenset({"youtube.com", "youtube-nocookie.com", "youtu.be"})
_VIDEO_PATHS = ("/watch", "/shorts/", "/embed/", "/live/", "/v/", "/clip/")

_CODEC_RANK = {"avc1": 4, "avc3": 4, "h264": 4, "hvc1": 3, "hev1": 3, "hevc": 3, "vp09": 2, "vp9": 2, "av01": 1}


class _CancelledDownload(Exception):
    """Raised inside yt-dlp progress hook when the user pauses or cancels."""


def _import_ytdlp():
    try:
        from core.streaming import ytdlp_update
        ytdlp_update.activate()
        import yt_dlp
        return yt_dlp
    except ImportError as exc:
        raise StreamError(
            "yt-dlp is required to download YouTube videos. Install it with: pip install yt-dlp"
        ) from exc


def is_youtube_url(url: str) -> bool:
    """True when *url* points to a YouTube video (watch, shorts, embed, youtu.be)."""
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return False
    if parts.scheme.lower() not in ("http", "https"):
        return False
    host = (parts.hostname or "").lower()
    if host == "youtu.be":
        return bool(parts.path.strip("/"))
    if host not in _YOUTUBE_HOSTS and not any(host.endswith("." + h) for h in ("youtube.com", "youtube-nocookie.com")):
        return False
    path = parts.path or "/"
    if path == "/watch":
        qs = parse_qs(parts.query)
        return bool(qs.get("v") and qs["v"][0].strip())
    return any(path.startswith(prefix) and len(path) > len(prefix) for prefix in _VIDEO_PATHS[1:])


def _codec_rank(codec: str | None) -> int:
    if not codec or codec == "none":
        return 0
    head = codec.lower().split(".", 1)[0]
    return _CODEC_RANK.get(head, 0)


def _format_size(fmt: dict, duration: float | None) -> int | None:
    size = fmt.get("filesize") or fmt.get("filesize_approx")
    if isinstance(size, (int, float)) and size > 0:
        return int(size)
    tbr = fmt.get("tbr") or fmt.get("vbr") or fmt.get("abr")
    if isinstance(tbr, (int, float)) and tbr > 0 and duration and duration > 0:
        return int(tbr * 1000 * duration / 8)
    return None


def _is_audio_only(fmt: dict) -> bool:
    vcodec = fmt.get("vcodec")
    acodec = fmt.get("acodec")
    return (not vcodec or vcodec == "none") and bool(acodec and acodec != "none")


def _is_video(fmt: dict) -> bool:
    vcodec = fmt.get("vcodec")
    height = fmt.get("height")
    return bool(vcodec and vcodec != "none" and isinstance(height, int) and height > 0)


def _audio_rank(fmt: dict) -> tuple[int, float]:
    ext_score = 2 if fmt.get("ext") == "m4a" else (1 if "mp4a" in (fmt.get("acodec") or "") else 0)
    bitrate = float(fmt.get("abr") or fmt.get("tbr") or 0)
    return ext_score, bitrate


def _video_rank(fmt: dict) -> tuple[int, int, float]:
    codec = _codec_rank(fmt.get("vcodec"))
    mp4 = 1 if fmt.get("ext") == "mp4" else 0
    bitrate = float(fmt.get("vbr") or fmt.get("tbr") or 0)
    return codec, mp4, bitrate


def _build_qualities(info: dict) -> list[Quality]:
    formats = [f for f in (info.get("formats") or []) if not f.get("has_drm")]
    duration = info.get("duration")
    if not isinstance(duration, (int, float)) or duration <= 0:
        duration = None

    audio_formats = [f for f in formats if _is_audio_only(f)]
    best_audio = max(audio_formats, key=_audio_rank, default=None)
    best_audio_size = _format_size(best_audio, duration) if best_audio else None
    best_audio_bw = int((best_audio.get("abr") or best_audio.get("tbr") or 0) * 1000) if best_audio else 0

    by_height: dict[int, dict] = {}
    for fmt in formats:
        if not _is_video(fmt):
            continue
        h = int(fmt["height"])
        current = by_height.get(h)
        if current is None or _video_rank(fmt) > _video_rank(current):
            by_height[h] = fmt

    result: list[Quality] = []
    for height in sorted(by_height, reverse=True):
        fmt = by_height[height]
        has_audio = bool(fmt.get("acodec") and fmt.get("acodec") != "none")
        v_size = _format_size(fmt, duration)
        if has_audio:
            total_size = v_size
            bw = int((fmt.get("tbr") or 0) * 1000)
            codecs = ", ".join(c for c in (fmt.get("vcodec"), fmt.get("acodec")) if c and c != "none")
        else:
            total_size = (v_size + best_audio_size) if (v_size and best_audio_size) else v_size
            bw = int((fmt.get("vbr") or fmt.get("tbr") or 0) * 1000) + best_audio_bw
            codecs = ", ".join(c for c in (fmt.get("vcodec"), best_audio.get("acodec") if best_audio else None)
                               if c and c != "none")
        result.append(Quality(
            id=f"{height}p",
            label=height_label(height),
            height=height,
            width=fmt.get("width"),
            bandwidth=bw,
            codecs=codecs,
            estimated_size=total_size,
        ))

    if best_audio is not None:
        result.append(Quality(
            id=AUDIO_ONLY,
            label="Audio only",
            height=None,
            width=None,
            bandwidth=best_audio_bw,
            codecs=str(best_audio.get("acodec") or ""),
            estimated_size=best_audio_size,
        ))
    return result


def _http_headers(headers: dict[str, str] | None) -> dict[str, str]:
    """Browser headers are deliberately not passed to yt-dlp.

    yt-dlp picks its own YouTube clients and their identities. The browser's
    YouTube cookies make it treat the request as a signed-in session, for
    which YouTube often returns no playable formats ("Requested format is not
    available"), and a browser User-Agent breaks its non-web clients. Public
    videos need neither, and the user's session then stays in the browser.
    """
    return {}


def analyze_youtube(url: str, headers: dict[str, str] | None = None) -> dict:
    """Inspect a YouTube URL and return the same quality dict as analyze_streams."""
    yt_dlp = _import_ytdlp()
    opts: dict = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "noplaylist": True,
        "socket_timeout": 20,
        # Report "no formats" through our own message instead of an exception.
        "ignore_no_formats_error": True,
    }
    http_headers = _http_headers(headers)
    if http_headers:
        opts["http_headers"] = http_headers
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=False)
    except Exception as exc:
        msg = str(exc)
        if "DRM" in msg.upper():
            raise ProtectedStreamError("This video is DRM-protected and cannot be downloaded.") from exc
        raise StreamError(f"Could not read YouTube video info: {msg}") from exc

    if not isinstance(info, dict):
        raise StreamError("No video information was returned for this YouTube address.")
    if info.get("is_live"):
        raise LiveStreamError("Live streams are not supported yet.")
    if info.get("_has_drm"):
        raise ProtectedStreamError("This video is DRM-protected and cannot be downloaded.")

    qualities = _build_qualities(info)
    if not qualities:
        raise StreamError("No downloadable video formats were found for this YouTube video.")
    return {
        "ok": True,
        "url": url,
        "stream": YTDLP,
        "title": str(info.get("title") or "").strip(),
        "duration": info.get("duration"),
        "qualities": [q.to_dict() for q in qualities],
    }


def format_selector(quality_id: str | None, has_ffmpeg: bool) -> str:
    """Build a yt-dlp format selector for the chosen quality id."""
    if quality_id == AUDIO_ONLY:
        return "bestaudio[ext=m4a]/bestaudio/best"
    height: int | None = None
    if quality_id and quality_id.endswith("p") and quality_id[:-1].isdigit():
        height = int(quality_id[:-1])
    if height is not None:
        if has_ffmpeg:
            # The exact height first (above 1080p YouTube only has VP9/AV1),
            # MP4/AVC preferred at that height, then the nearest lower one.
            return (
                f"bestvideo[height={height}][vcodec^=avc1]+bestaudio[ext=m4a]/"
                f"bestvideo[height={height}][vcodec^=vp09]+bestaudio[ext=m4a]/"
                f"bestvideo[height={height}][ext=mp4]+bestaudio[ext=m4a]/"
                f"bestvideo[height={height}]+bestaudio[ext=m4a]/"
                f"bestvideo[height={height}]+bestaudio/"
                f"bestvideo[height<={height}][ext=mp4]+bestaudio[ext=m4a]/"
                f"bestvideo[height<={height}]+bestaudio/"
                f"best[height<={height}]/best"
            )
        return f"best[height<={height}][ext=mp4]/best[height<={height}]/best"
    if has_ffmpeg:
        return ("bestvideo[vcodec^=avc1]+bestaudio[ext=m4a]/"
                "bestvideo[ext=mp4]+bestaudio[ext=m4a]/bestvideo+bestaudio/best")
    return "best[ext=mp4]/best"


class YtdlpTransfer:
    """Downloads a YouTube video using yt-dlp, reporting progress to HttpEngine."""

    accept_ranges = False  # resume is handled by yt-dlp's .part files in folder

    def __init__(
        self,
        url: str,
        quality_id: str | None,
        target: Path,
        headers: dict[str, str],
        connections: int,
        on_bytes: Callable[[int], None],
        ffmpeg: Path | None,
        speed_limit_bps: int = 0,
    ) -> None:
        self._url = url
        self._quality_id = quality_id
        self._target = target
        self._headers = headers
        self._connections = max(1, min(connections, 8))
        self._on_bytes = on_bytes
        self._ffmpeg = ffmpeg
        self._speed_limit_bps = max(0, speed_limit_bps)
        self.folder = parts_dir(target)
        self.downloaded = 0
        self.total_size: int | None = None
        self.active_connections = 0
        self.output_path: Path | None = None
        self.media: dict[str, str] = {}
        self._cancel = threading.Event()
        self._file_bytes: dict[str, int] = {}
        self._file_totals: dict[str, int] = {}

    def cancel(self) -> None:
        self._cancel.set()

    def _progress_hook(self, status: dict) -> None:
        if self._cancel.is_set():
            raise _CancelledDownload()
        state = status.get("status")
        filename = str(status.get("filename") or "stream")
        if state == "downloading":
            self.active_connections = 1
            now_bytes = int(status.get("downloaded_bytes") or 0)
            prev = self._file_bytes.get(filename, 0)
            delta = max(0, now_bytes - prev)
            self._file_bytes[filename] = max(prev, now_bytes)
            total = status.get("total_bytes") or status.get("total_bytes_estimate")
            if isinstance(total, (int, float)) and total > 0:
                self._file_totals[filename] = int(total)
            self.downloaded = sum(self._file_bytes.values())
            if self._file_totals:
                self.total_size = max(sum(self._file_totals.values()), self.downloaded)
            if delta > 0:
                self._on_bytes(delta)
        elif state == "finished":
            total = int(status.get("total_bytes") or status.get("downloaded_bytes") or 0)
            if total > 0:
                prev = self._file_bytes.get(filename, 0)
                if total > prev:
                    self._file_bytes[filename] = total
                    self._on_bytes(total - prev)
                self._file_totals[filename] = total
                self.downloaded = sum(self._file_bytes.values())
                self.total_size = max(sum(self._file_totals.values()), self.downloaded)

    def _run_sync(self) -> Path:
        yt_dlp = _import_ytdlp()
        self.folder.mkdir(parents=True, exist_ok=True)
        has_ffmpeg = self._ffmpeg is not None
        is_audio = self._quality_id == AUDIO_ONLY
        opts: dict = {
            "quiet": True,
            "no_warnings": True,
            "noprogress": True,
            "noplaylist": True,
            "continuedl": True,
            "concurrent_fragment_downloads": self._connections,
            "format": format_selector(self._quality_id, has_ffmpeg),
            "outtmpl": str(self.folder / "output.%(ext)s"),
            "progress_hooks": [self._progress_hook],
            "socket_timeout": 30,
            "retries": 5,
            "fragment_retries": 5,
        }
        if has_ffmpeg:
            opts["ffmpeg_location"] = str(self._ffmpeg.parent)
            if not is_audio:
                opts["merge_output_format"] = "mp4"
        if self._speed_limit_bps > 0:
            opts["ratelimit"] = self._speed_limit_bps
        http_headers = _http_headers(self._headers)
        if http_headers:
            opts["http_headers"] = http_headers

        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(self._url, download=True)
            if isinstance(info, dict):
                if info.get("height"):
                    self.media["resolution"] = height_label(int(info["height"]))
                vcodec = info.get("vcodec")
                if vcodec and vcodec != "none":
                    self.media["video_codec"] = str(vcodec)
                acodec = info.get("acodec")
                if acodec and acodec != "none":
                    self.media["audio_codec"] = str(acodec)
                requested = info.get("requested_downloads") or []
                for entry in requested:
                    fp = entry.get("filepath")
                    if fp and Path(fp).is_file():
                        return Path(fp)
                prepared = Path(ydl.prepare_filename(info))
                if prepared.is_file():
                    return prepared
                if not is_audio and prepared.with_suffix(".mp4").is_file():
                    return prepared.with_suffix(".mp4")

        # Fallback: locate the merged output file in self.folder
        candidates = sorted(
            (p for p in self.folder.glob("output.*")
             if p.is_file() and not p.name.endswith((".part", ".ytdl", ".tmp"))),
            key=lambda p: p.stat().st_size,
            reverse=True,
        )
        if not candidates:
            raise StreamError("yt-dlp finished without producing a video file.")
        return candidates[0]

    async def run(self) -> Path:
        worker = asyncio.ensure_future(asyncio.to_thread(self._run_sync))
        try:
            self.output_path = await asyncio.shield(worker)
            return self.output_path
        except _CancelledDownload as exc:
            raise asyncio.CancelledError() from exc
        except asyncio.CancelledError:
            # Pause / delete: stop yt-dlp at its next progress report and wait
            # for the thread, so a quick resume never shares the folder with it.
            self._cancel.set()
            await asyncio.wait([worker], timeout=8)
            raise
        except StreamError:
            raise
        except Exception as exc:
            if self._cancel.is_set():
                raise asyncio.CancelledError() from exc
            raise StreamError(f"YouTube download failed: {exc}") from exc
        finally:
            self.active_connections = 0
