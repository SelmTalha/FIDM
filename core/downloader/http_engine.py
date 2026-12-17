"""The HTTP/HTTPS download engine.

Runs an asyncio event loop on its own thread, so network I/O never blocks
the GUI. DownloadManager calls ``start`` / ``stop`` / ``stats`` from any
thread; the engine reports back through the manager's ``report_*``
methods (which notify the UI through the bridge).

One download's life:
    probe → (rename from Content-Disposition) → resume or fresh state
    → SegmentedTransfer → size check → rename .fidm-part to the final name
Network failures are retried with exponential backoff; HTTP errors that
retrying cannot fix fail at once with a readable message.
"""

from __future__ import annotations

import asyncio
import logging
import os
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

import httpx

from core.config import ConfigManager
from core.downloader import resume_manager
from core.downloader.connection_manager import ConnectionManager
from core.downloader.file_naming import ensure_extension, unique_filename
from core.downloader.rate_limiter import RateLimiter
from core.downloader.resume_manager import ResumeState, Segment
from core.downloader.segment_engine import (
    DEFAULT_MIN_SPLIT,
    PermanentError,
    ProbeResult,
    ResourceChanged,
    SegmentedTransfer,
    SpeedMeter,
    TransferError,
    describe_network_error,
    probe,
)
from core.models import DownloadItem, TransferStats
from core.security.download_validator import PathSecurityError, safe_target_path
from core.streaming import ffmpeg as ff
from core.streaming import manifest, quality
from core.streaming import stream_transfer
from core.streaming.models import YTDLP, StreamError
from core.streaming.stream_transfer import StreamTransfer
from core.streaming.ytdlp import YtdlpTransfer, is_youtube_url

if TYPE_CHECKING:
    from core.downloader.download_manager import DownloadManager

log = logging.getLogger(__name__)

MAX_RETRIES = 5
MAX_BACKOFF = 60.0


@dataclass
class _Job:
    item: DownloadItem
    meter: SpeedMeter = field(default_factory=SpeedMeter)
    received: int = 0  # bytes received in this session
    reported: int = 0
    progressed: bool = False
    transfer: SegmentedTransfer | None = None
    state: ResumeState | None = None
    last_report_at: float = field(default_factory=time.monotonic)

    def on_bytes(self, n: int) -> None:
        self.received += n
        self.progressed = True
        self.meter.add(n)


class HttpEngine:
    def __init__(self, config: ConfigManager, *, min_segment_size: int = DEFAULT_MIN_SPLIT,
                 retry_base_delay: float = 1.0, max_retries: int = MAX_RETRIES,
                 progress_interval: float = 0.5, state_save_interval: float = 2.0) -> None:
        self._config = config
        self._min_split = min_segment_size
        self._retry_base = retry_base_delay
        self._max_retries = max_retries
        self._interval = progress_interval
        self._save_interval = state_save_interval
        self._manager: DownloadManager | None = None
        self._connections = ConnectionManager()
        self._limiter = RateLimiter(config.config.speed_limit_kbps * 1024)
        config.add_listener(self._on_config_changed)
        self._tasks: dict[int, asyncio.Task] = {}
        self._live: dict[int, TransferStats] = {}
        self._live_lock = threading.Lock()
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._run_loop, name="fidm-engine", daemon=True)
        self._thread.start()
        self._closed = False

    def _run_loop(self) -> None:
        asyncio.set_event_loop(self._loop)
        self._loop.run_forever()

    def _on_config_changed(self, old, new) -> None:
        if old.speed_limit_kbps != new.speed_limit_kbps:
            self._limiter.set_limit(new.speed_limit_kbps * 1024)

    # -- DownloadEngine protocol --------------------------------------------

    def bind(self, manager: "DownloadManager") -> None:
        self._manager = manager

    def start(self, item: DownloadItem) -> None:
        if self._closed:
            raise RuntimeError("The download engine has been shut down.")
        self._loop.call_soon_threadsafe(self._spawn, item)

    def stop(self, download_id: int) -> None:
        """Stop a transfer; blocks (briefly) until its progress is saved."""
        if self._closed:
            return
        if threading.current_thread() is self._thread:
            task = self._tasks.get(download_id)
            if task:
                task.cancel()
            return
        future = asyncio.run_coroutine_threadsafe(self._cancel(download_id), self._loop)
        try:
            future.result(timeout=15)
        except Exception:
            log.exception("Stopping download %d did not finish cleanly", download_id)

    def stats(self, download_id: int) -> TransferStats | None:
        with self._live_lock:
            return self._live.get(download_id)

    def discard(self, item: DownloadItem) -> None:
        """Delete the partial files of a download that is being removed."""
        resume_manager.discard(item.target_path)
        stream_transfer.discard(item.target_path)

    def close(self) -> None:
        if self._closed:
            return
        future = asyncio.run_coroutine_threadsafe(self._shutdown(), self._loop)
        try:
            future.result(timeout=20)
        except Exception:
            log.exception("Engine shutdown did not finish cleanly")
        self._closed = True
        self._loop.call_soon_threadsafe(self._loop.stop)
        self._thread.join(timeout=5)

    # -- loop-side ----------------------------------------------------------

    def _spawn(self, item: DownloadItem) -> None:
        existing = self._tasks.get(item.id)
        if existing is not None and not existing.done():
            log.warning("Download %d is already running", item.id)
            return
        task = self._loop.create_task(self._run(item), name=f"download-{item.id}")
        self._tasks[item.id] = task

        def forget(t: asyncio.Task, download_id: int = item.id) -> None:
            if self._tasks.get(download_id) is t:
                del self._tasks[download_id]
        task.add_done_callback(forget)

    async def _cancel(self, download_id: int) -> None:
        task = self._tasks.get(download_id)
        if task is None:
            return
        task.cancel()
        await asyncio.wait([task], timeout=10)

    async def _shutdown(self) -> None:
        tasks = list(self._tasks.values())
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.wait(tasks, timeout=10)
        await self._connections.aclose()

    async def _run(self, item: DownloadItem) -> None:
        manager = self._manager
        assert manager is not None, "engine is not bound to a DownloadManager"
        job = _Job(item)
        attempt = 0
        restarted = False
        log.info("Starting download %d: %s", item.id, item.url)
        try:
            while True:
                job.progressed = False
                try:
                    await self._attempt(job)
                    return
                except ResourceChanged as exc:
                    resume_manager.discard(job.item.target_path)
                    if restarted:
                        manager.report_failed(job.item.id, str(exc))
                        return
                    log.warning("Download %d: %s Starting again from zero.", job.item.id, exc)
                    restarted = True
                    continue
                except PermanentError as exc:
                    log.warning("Download %d failed: %s", job.item.id, exc)
                    manager.report_failed(job.item.id, str(exc))
                    return
                except (PathSecurityError, StreamError) as exc:
                    log.warning("Download %d failed: %s", job.item.id, exc)
                    manager.report_failed(job.item.id, str(exc))
                    return
                except OSError as exc:
                    message = f"Could not write the file: {exc.strerror or exc}"
                    log.warning("Download %d failed: %s", job.item.id, message)
                    manager.report_failed(job.item.id, message)
                    return
                except (httpx.UnsupportedProtocol, httpx.InvalidURL, httpx.TooManyRedirects) as exc:
                    manager.report_failed(job.item.id, f"The link cannot be downloaded: {exc}")
                    return
                except (TransferError, httpx.TransportError) as exc:
                    message = str(exc) if isinstance(exc, TransferError) else describe_network_error(exc)
                    if job.progressed:
                        attempt = 0  # it was working; start counting again
                    attempt += 1
                    if attempt > self._max_retries:
                        manager.report_failed(job.item.id, f"{message} (gave up after {self._max_retries} retries)")
                        return
                    retry_after = exc.retry_after if isinstance(exc, TransferError) else None
                    delay = retry_after if retry_after is not None else min(
                        self._retry_base * 2 ** (attempt - 1), MAX_BACKOFF)
                    log.warning("Download %d: %s Retry %d/%d in %.0fs",
                                job.item.id, message, attempt, self._max_retries, delay)
                    await asyncio.sleep(delay)
        except asyncio.CancelledError:
            log.info("Download %d stopped", job.item.id)
            raise
        except Exception as exc:  # a bug: fail the download, keep the engine alive
            log.exception("Unexpected error in download %d", job.item.id)
            manager.report_failed(job.item.id, f"Internal error: {exc}")
        finally:
            with self._live_lock:
                self._live.pop(job.item.id, None)

    async def _attempt(self, job: _Job) -> None:
        manager = self._manager
        item = job.item
        headers: dict[str, str] = {}
        if item.page_url:
            headers["Referer"] = item.page_url
        headers.update(manager.session_headers(item.id))
        if item.stream_kind == YTDLP or is_youtube_url(item.url):
            await self._attempt_ytdlp(job, headers)
            return
        if item.stream_kind:
            await self._attempt_stream(job, headers)
            return

        info = await probe(self._connections.client, item.url, headers)
        target = safe_target_path(item.save_dir, item.file_name)
        state = resume_manager.load_state(target)
        if state is not None and not resume_manager.is_compatible(
                state, info.total_size, info.accept_ranges, info.etag, info.last_modified):
            log.info("Download %d: the server's file differs from the partial data; starting over", item.id)
            resume_manager.discard(target)
            state = None

        if state is None:
            item = self._maybe_rename(job, info)
            target = safe_target_path(item.save_dir, item.file_name)
        job.item = item = manager.report_metadata(item.id, total_size=info.total_size,
                                                  mime_type=info.content_type)
        target.parent.mkdir(parents=True, exist_ok=True)

        if state is None:
            ranged = info.accept_ranges and info.total_size is not None
            end = info.total_size - 1 if info.total_size else -1
            state = ResumeState(url=item.url, total_size=info.total_size, accept_ranges=ranged,
                                etag=info.etag, last_modified=info.last_modified,
                                segments=[Segment(0, end)] if info.total_size != 0 else [])
        job.state = state
        if info.total_size != 0 and not (state.segments and all(s.done for s in state.segments)):
            await self._transfer(job, info, target, headers)
        self._finish(job, target)

    async def _attempt_stream(self, job: _Job, headers: dict[str, str]) -> None:
        """HLS / DASH: read the manifest, fetch the chosen tracks, join them."""
        manager = self._manager
        item = job.item
        client = self._connections.client
        fetch = manifest.fetcher(client, headers)
        info = await manifest.load(fetch, item.url)
        video, audio = quality.select(info, item.stream_quality)
        if video is None and audio is None:
            raise StreamError("The stream has nothing FIDM can download.")
        await manifest.load_segments(fetch, info, video, audio)
        media = {
            "resolution": quality.height_label(video.height) if video is not None and video.height else None,
            "video_codec": video.codecs.split(",")[0].strip() if video is not None and video.codecs else None,
            "audio_codec": (audio.codecs if audio is not None else
                            next((c.strip() for c in (video.codecs if video else "").split(",")[1:]), None)),
        }
        job.item = item = manager.report_metadata(item.id, media=media)
        target = safe_target_path(item.save_dir, item.file_name)
        target.parent.mkdir(parents=True, exist_ok=True)
        tool = ff.find_ffmpeg(self._config.config.ffmpeg_path)
        transfer = StreamTransfer(
            client, info, video, audio, target, headers,
            connections=self._config.config.connections_per_download,
            on_bytes=job.on_bytes, ffmpeg=tool, rate_limiter=self._limiter)
        job.state = transfer
        job.transfer = transfer
        job.last_report_at = time.monotonic()
        reporter = asyncio.create_task(self._report_loop(job, target))
        try:
            await transfer.run()
        finally:
            reporter.cancel()
            try:
                await reporter
            except asyncio.CancelledError:
                pass
            self._report(job, final=True)

        log.info("Download %d: joining the stream%s", item.id, "" if tool else " (FFmpeg not found)")
        try:
            joined = await transfer.join(transfer.folder / f"joined{target.suffix}")
        except RuntimeError as exc:
            raise StreamError(str(exc)) from exc
        if joined.suffix.lower() != target.suffix.lower():
            item = manager.report_metadata(item.id, file_name=target.with_suffix(joined.suffix).name)
        final = safe_target_path(item.save_dir, item.file_name)
        if final.exists():
            name = unique_filename(final.parent, final.name)
            item = manager.report_metadata(item.id, file_name=name)
            final = safe_target_path(item.save_dir, item.file_name)
        os.replace(joined, final)
        stream_transfer.discard(target)
        size = final.stat().st_size
        log.info("Download %d completed: %s (%d bytes)", item.id, final, size)
        manager.report_progress(item.id, size, size)
        manager.report_completed(item.id)

    async def _attempt_ytdlp(self, job: _Job, headers: dict[str, str]) -> None:
        """YouTube (yt-dlp): download selected quality and merge with FFmpeg."""
        manager = self._manager
        item = job.item
        target = safe_target_path(item.save_dir, item.file_name)
        target.parent.mkdir(parents=True, exist_ok=True)
        tool = ff.find_ffmpeg(self._config.config.ffmpeg_path)
        limit_bps = getattr(self._config.config, "speed_limit_kbps", 0) * 1024
        transfer = YtdlpTransfer(
            url=item.url,
            quality_id=item.stream_quality,
            target=target,
            headers=headers,
            connections=self._config.config.connections_per_download,
            on_bytes=job.on_bytes,
            ffmpeg=tool,
            speed_limit_bps=limit_bps,
        )
        job.state = transfer
        job.transfer = transfer
        job.last_report_at = time.monotonic()
        reporter = asyncio.create_task(self._report_loop(job, target))
        try:
            output = await transfer.run()
        finally:
            reporter.cancel()
            try:
                await reporter
            except asyncio.CancelledError:
                pass
            self._report(job, final=True)

        if transfer.media:
            job.item = item = manager.report_metadata(item.id, media=transfer.media)
        if output.suffix and output.suffix.lower() != target.suffix.lower():
            job.item = item = manager.report_metadata(item.id, file_name=target.with_suffix(output.suffix).name)
        final = safe_target_path(item.save_dir, item.file_name)
        if final.exists():
            name = unique_filename(final.parent, final.name)
            job.item = item = manager.report_metadata(item.id, file_name=name)
            final = safe_target_path(item.save_dir, item.file_name)
        os.replace(output, final)
        stream_transfer.discard(target)
        size = final.stat().st_size
        log.info("Download %d completed: %s (%d bytes)", item.id, final, size)
        manager.report_progress(item.id, size, size)
        manager.report_completed(item.id)

    def _maybe_rename(self, job: _Job, info: ProbeResult) -> DownloadItem:
        """Use the server's file name / type when FIDM picked the name itself."""
        item = job.item
        if not item.auto_name:
            return item
        name = ensure_extension(info.filename or item.file_name, info.content_type)
        if name == item.file_name:
            return item
        log.info("Download %d: using the server's file name %r", item.id, name)
        resume_manager.discard(item.target_path)  # leftovers under the old name
        job.item = self._manager.report_metadata(item.id, file_name=name)
        return job.item

    async def _transfer(self, job: _Job, info: ProbeResult, target: Path, headers: dict[str, str]) -> None:
        state = job.state
        part = resume_manager.part_path(target)
        if state.accept_ranges and not part.exists():
            # A state file without its data is useless.
            for segment in state.segments:
                segment.downloaded = 0
        connections = self._config.config.connections_per_download if state.accept_ranges else 1
        transfer = SegmentedTransfer(
            self._connections, url=info.final_url, part_file=part, state=state,
            max_connections=connections, headers=headers, if_range=info.if_range,
            on_bytes=job.on_bytes, min_split=self._min_split, rate_limiter=self._limiter,
        )
        job.transfer = transfer
        job.last_report_at = time.monotonic()
        reporter =asyncio.create_task(self._report_loop(job, target))
        try:
            await transfer.run()
        finally:
            reporter.cancel()
            try:
                await reporter
            except asyncio.CancelledError:
                pass
            self._report(job, final=True)
            if state.accept_ranges and not all(s.done for s in state.segments):
                resume_manager.save_state(target, state)

    async def _report_loop(self, job: _Job, target: Path) -> None:
        last_save = time.monotonic()
        while True:
            await asyncio.sleep(self._interval)
            self._report(job)
            if job.state.accept_ranges and time.monotonic() - last_save >= self._save_interval:
                resume_manager.save_state(target, job.state)
                last_save = time.monotonic()

    def _report(self, job: _Job, final: bool = False) -> None:
        state = job.state
        now = time.monotonic()
        seconds = now - job.last_report_at
        job.last_report_at = now
        delta = job.received - job.reported
        job.reported = job.received
        self._manager.report_progress(job.item.id, state.downloaded, state.total_size,
                                      transferred=delta, seconds=max(seconds, 0.0))
        speed = 0.0 if final else job.meter.speed(now)
        eta = None
        if speed > 0 and state.total_size is not None:
            eta = max(state.total_size - state.downloaded, 0) / speed
        connections = job.transfer.active_connections if job.transfer and not final else 0
        with self._live_lock:
            if final:
                self._live.pop(job.item.id, None)
            else:
                self._live[job.item.id] = TransferStats(speed=speed, eta_seconds=eta,
                                                        connections=connections)

    def _finish(self, job: _Job, target: Path) -> None:
        """Check the data and move it to its final name."""
        state = job.state
        item = job.item
        part = resume_manager.part_path(target)
        if not part.exists():
            part.touch()  # empty file
        size = part.stat().st_size
        expected = state.total_size if state.total_size is not None else state.downloaded
        if size != expected or state.downloaded != expected:
            raise ResourceChanged(
                f"Integrity check failed: expected {expected} bytes, got {size} on disk "
                f"and {state.downloaded} received.")

        final = target
        if final.exists():
            # Something created a file with this name meanwhile; never overwrite it.
            name = unique_filename(final.parent, final.name)
            item = self._manager.report_metadata(item.id, file_name=name)
            final = safe_target_path(item.save_dir, item.file_name)
        os.replace(part, final)
        resume_manager.discard(target)
        resume_manager.discard(final)
        log.info("Download %d completed: %s (%d bytes)", item.id, final, size)
        self._manager.report_progress(item.id, size, size)
        self._manager.report_completed(item.id)
