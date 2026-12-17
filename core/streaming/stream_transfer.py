"""Downloading an HLS or DASH stream: segments in parallel, then joined.

Segments go into a folder next to the target (``<name>.fidm-stream``); each
is written to ``.tmp`` and renamed when complete, so stopping and starting
again only fetches what is missing. When every segment is there, the tracks
are joined into one file with FFmpeg (for HLS through a local playlist, so
FFmpeg also handles AES-128 decryption and discontinuities).
"""

from __future__ import annotations

import asyncio
import logging
import os
import shutil
from pathlib import Path
from typing import Callable

import httpx

from core.downloader.segment_engine import TransferError, describe_network_error
from core.streaming import ffmpeg as ff
from core.streaming.models import HLS, HlsKey, MediaSegment, Resource, StreamError, StreamInfo, Track

log = logging.getLogger(__name__)

CHUNK = 256 * 1024
SEGMENT_RETRIES = 3


def parts_dir(target: Path) -> Path:
    return target.with_name(target.name + ".fidm-stream")


def discard(target: Path) -> None:
    shutil.rmtree(parts_dir(target), ignore_errors=True)


class StreamTransfer:
    """Progress attributes mirror ResumeState so the engine can report them."""

    accept_ranges = False  # resume is per segment, not saved as a state file

    def __init__(self, client: httpx.AsyncClient, info: StreamInfo, video: Track | None,
                 audio: Track | None, target: Path, headers: dict[str, str], connections: int,
                 on_bytes: Callable[[int], None], ffmpeg: Path | None, rate_limiter=None) -> None:
        self._client = client
        self._info = info
        self._tracks = [(prefix, track) for prefix, track in (("v", video), ("a", audio)) if track]
        self._target = target
        self._headers = headers
        self._connections = max(1, min(connections, 16))
        self._on_bytes = on_bytes
        self._ffmpeg = ffmpeg
        self._limiter = rate_limiter
        self.folder = parts_dir(target)
        self.downloaded = 0
        self.total_size: int | None = None
        self.active_connections = 0
        self._jobs: list[tuple[Resource, Path]] = []
        self._done_count = 0
        self._estimate = sum(t.bandwidth for _, t in self._tracks) * (info.duration or 0) / 8
        self._suffix = {prefix: ".m4s" if track.init or any(s.init for s in track.segments) else ".ts"
                        for prefix, track in self._tracks}

    # -- plan ---------------------------------------------------------------

    def _plan(self) -> None:
        """Every file to fetch: init sections, keys and segments, per track."""
        jobs: list[tuple[Resource, Path]] = []
        for prefix, track in self._tracks:
            inits: dict[Resource, str] = {}
            keys: dict[str, str] = {}
            if track.init is not None:
                inits[track.init] = f"{prefix}-init-0.mp4"
            for segment in track.segments:
                if segment.init is not None and segment.init not in inits:
                    inits[segment.init] = f"{prefix}-init-{len(inits)}.mp4"
                if segment.key is not None and segment.key.uri not in keys:
                    keys[segment.key.uri] = f"{prefix}-key-{len(keys)}.key"
            track_files = [(resource, self.folder / name) for resource, name in inits.items()]
            track_files += [(Resource(uri), self.folder / name) for uri, name in keys.items()]
            track_files += [(segment.resource, self.folder / self._segment_name(prefix, i))
                            for i, segment in enumerate(track.segments)]
            jobs += track_files
            setattr(self, f"_{prefix}_inits", inits)
            setattr(self, f"_{prefix}_keys", keys)
        self._jobs = jobs

    def _segment_name(self, prefix: str, index: int) -> str:
        # FFmpeg's HLS reader only opens segments with a known extension.
        return f"{prefix}-{index:06d}{self._suffix[prefix]}"

    def _update_totals(self) -> None:
        count = len(self._jobs)
        if self._done_count >= count:
            self.total_size = self.downloaded
        elif self._done_count >= 3:
            self.total_size = int(self.downloaded / self._done_count * count)
        elif self._estimate:
            self.total_size = int(self._estimate)

    # -- download -----------------------------------------------------------

    async def run(self) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        self._plan()
        pending = []
        for resource, path in self._jobs:
            if path.exists():
                self.downloaded += path.stat().st_size
                self._done_count += 1
            else:
                pending.append((resource, path))
        self._update_totals()
        log.info("Stream: %d files, %d already here", len(self._jobs), len(self._jobs) - len(pending))
        queue: asyncio.Queue = asyncio.Queue()
        for job in pending:
            queue.put_nowait(job)
        workers = [asyncio.create_task(self._worker(queue)) for _ in range(min(self._connections, len(pending)))]
        try:
            await asyncio.gather(*workers)
        finally:
            for worker in workers:
                worker.cancel()
            await asyncio.gather(*workers, return_exceptions=True)
            self.active_connections = 0

    async def _worker(self, queue: asyncio.Queue) -> None:
        while True:
            try:
                resource, path = queue.get_nowait()
            except asyncio.QueueEmpty:
                return
            self.active_connections += 1
            try:
                await self._fetch_with_retries(resource, path)
            finally:
                self.active_connections -= 1

    async def _fetch_with_retries(self, resource: Resource, path: Path) -> None:
        for attempt in range(1, SEGMENT_RETRIES + 1):
            try:
                await self._fetch(resource, path)
                return
            except (TransferError, httpx.TransportError) as exc:
                if attempt == SEGMENT_RETRIES:
                    if isinstance(exc, httpx.TransportError):
                        raise TransferError(describe_network_error(exc)) from exc
                    raise
                await asyncio.sleep(attempt)

    async def _fetch(self, resource: Resource, path: Path) -> None:
        headers = dict(self._headers)
        if resource.byte_range is not None:
            headers["Range"] = resource.byte_range.header
        temp = path.with_suffix(path.suffix + ".tmp")
        received = 0
        async with self._client.stream("GET", resource.url, headers=headers, follow_redirects=True) as response:
            if response.status_code >= 400:
                raise TransferError(f"A part of the stream could not be loaded (HTTP {response.status_code}).")
            with open(temp, "wb") as handle:
                async for chunk in response.aiter_bytes(CHUNK):
                    handle.write(chunk)
                    received += len(chunk)
                    self.downloaded += len(chunk)
                    self._on_bytes(len(chunk))
                    if self._limiter is not None:
                        await self._limiter.consume(len(chunk))
        if resource.byte_range is not None and response.status_code == 200:
            # The server ignored the range: keep only the requested bytes.
            start, length = resource.byte_range.start, resource.byte_range.length
            with open(temp, "rb") as handle:
                handle.seek(start)
                data = handle.read(length)
            temp.write_bytes(data)
            self.downloaded -= received - len(data)
        os.replace(temp, path)
        self._done_count += 1
        self._update_totals()

    # -- join ---------------------------------------------------------------

    def _write_playlist(self, prefix: str, track: Track) -> Path:
        inits: dict[Resource, str] = getattr(self, f"_{prefix}_inits")
        keys: dict[str, str] = getattr(self, f"_{prefix}_keys")
        duration = max((s.duration for s in track.segments), default=1)
        lines = ["#EXTM3U", "#EXT-X-VERSION:7", f"#EXT-X-TARGETDURATION:{int(duration) + 1}",
                 "#EXT-X-MEDIA-SEQUENCE:0", "#EXT-X-PLAYLIST-TYPE:VOD"]
        current_key: HlsKey | None = None
        current_init: Resource | None = None
        for index, segment in enumerate(track.segments):
            if segment.discontinuity:
                lines.append("#EXT-X-DISCONTINUITY")
            if segment.key != current_key or (segment.key and not segment.key.iv):
                lines.append(self._key_line(segment, keys))
                current_key = segment.key
            if segment.init is not None and segment.init != current_init:
                lines.append(f'#EXT-X-MAP:URI="{inits[segment.init]}"')
                current_init = segment.init
            lines.append(f"#EXTINF:{segment.duration:.6f},")
            lines.append(self._segment_name(prefix, index))
        lines.append("#EXT-X-ENDLIST")
        playlist = self.folder / f"{prefix}.m3u8"
        playlist.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return playlist

    @staticmethod
    def _key_line(segment: MediaSegment, keys: dict[str, str]) -> str:
        if segment.key is None:
            return "#EXT-X-KEY:METHOD=NONE"
        # Without an IV the sequence number is the IV; the local playlist
        # renumbers segments, so write the original one out.
        iv = segment.key.iv or f"0x{segment.sequence:032x}"
        return f'#EXT-X-KEY:METHOD=AES-128,URI="{keys[segment.key.uri]}",IV={iv}'

    def _concat(self, prefix: str, track: Track) -> Path:
        """DASH: init segment followed by the media segments is a valid file."""
        inits: dict[Resource, str] = getattr(self, f"_{prefix}_inits")
        out = self.folder / f"{prefix}.track"
        with open(out, "wb") as handle:
            for name in inits.values():
                with open(self.folder / name, "rb") as part:
                    shutil.copyfileobj(part, handle)
            for index in range(len(track.segments)):
                with open(self.folder / self._segment_name(prefix, index), "rb") as part:
                    shutil.copyfileobj(part, handle)
        return out

    def _needs_ffmpeg(self) -> bool:
        if len(self._tracks) > 1:
            return True
        _, track = self._tracks[0]
        if self._info.kind == HLS:
            return any(s.key or s.discontinuity for s in track.segments) or \
                len({s.init for s in track.segments}) > 1
        return False

    async def join(self, output: Path) -> Path:
        """Join the tracks into ``output`` (its suffix may change); returns the file."""
        if not self._needs_ffmpeg() or self._ffmpeg is None:
            if self._needs_ffmpeg():
                raise StreamError(ff.FFMPEG_MISSING)
            prefix, track = self._tracks[0]
            source = self._concat(prefix, track)
            if self._ffmpeg is None:
                # No FFmpeg: keep the stream's own container.
                if self._info.kind == HLS and track.init is None and not any(s.init for s in track.segments):
                    output = output.with_suffix(".ts")
                elif "webm" in track.mime_type:
                    output = output.with_suffix(".webm")
                os.replace(source, output)
                return output
            inputs = [source]
        elif self._info.kind == HLS:
            inputs = [self._write_playlist(prefix, track) for prefix, track in self._tracks]
        else:
            inputs = [self._concat(prefix, track) for prefix, track in self._tracks]

        args: list[str] = []
        for path in inputs:
            if path.suffix == ".m3u8":
                args += ["-protocol_whitelist", "file,crypto,data", "-allowed_extensions", "ALL"]
            args += ["-i", str(path)]
        if len(inputs) == 2:
            args += ["-map", "0:v:0", "-map", "1:a:0"]
        else:
            args += ["-map", "0"]
        temp = output.with_name(output.stem + ".fidm-join" + output.suffix)
        try:
            await ff.run(self._ffmpeg, args + ["-c", "copy", "-movflags", "+faststart", str(temp)])
        except RuntimeError:
            if output.suffix.lower() == ".mkv":
                raise
            # Some codec combinations do not fit in MP4; Matroska takes them all.
            log.info("Joining into %s failed; trying Matroska", output.suffix)
            temp.unlink(missing_ok=True)
            output = output.with_suffix(".mkv")
            temp = output.with_name(output.stem + ".fidm-join.mkv")
            await ff.run(self._ffmpeg, args + ["-c", "copy", str(temp)])
        os.replace(temp, output)
        return output
