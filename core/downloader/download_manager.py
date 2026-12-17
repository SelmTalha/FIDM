"""The central download manager.

Every download operation in FIDM (from the UI today; from the browser
extension and the scheduler in later phases) goes through DownloadManager.
It validates input, owns the QueueManager and the history, decides what
starts next and hands work to a DownloadEngine.

Without an engine (tests, or if it failed to start) ``engine_available``
is False and queued downloads stay queued: nothing pretends to transfer.
"""

from __future__ import annotations

import logging
import threading
from enum import Enum
from pathlib import Path
from typing import Callable, Iterable, Protocol

from core.categories import CATEGORY_FOLDERS, categorize
from core.config import ConfigManager
from core.downloader.file_naming import ensure_extension, filename_from_url, stream_file_name, unique_filename
from core.downloader.queue_manager import QueueError, QueueManager
from core.models import (
    Category,
    DashboardStats,
    DownloadItem,
    DownloadQueue,
    DownloadStatus,
    Priority,
    TransferStats,
)
from core.security.download_validator import sanitize_filename, validate_save_dir
from core.security.url_validator import validate_url
from core.storage.database import Database
from core.storage.history import HistoryEntry, HistoryEvent, HistoryStore
from core.streaming.models import STREAM_KINDS

log = logging.getLogger(__name__)

S = DownloadStatus


class ManagerEvent(str, Enum):
    ADDED = "added"
    UPDATED = "updated"
    REMOVED = "removed"
    QUEUES_CHANGED = "queues_changed"


Listener = Callable[[ManagerEvent, "DownloadItem | None"], None]


class DownloadEngine(Protocol):
    """What a transfer engine must provide (see http_engine.HttpEngine).

    ``start`` must return quickly and do the transfer asynchronously,
    reporting back through DownloadManager.report_progress / report_metadata
    / report_completed / report_failed. ``stop`` returns once the transfer
    has stopped and its progress is saved. ``discard`` deletes the engine's
    temporary files for a download that is removed.
    """

    def bind(self, manager: "DownloadManager") -> None: ...

    def start(self, item: DownloadItem) -> None: ...

    def discard(self, item: DownloadItem) -> None: ...

    def stop(self, download_id: int) -> None: ...

    def stats(self, download_id: int) -> TransferStats | None: ...


class DownloadManager:
    def __init__(self, db: Database, config: ConfigManager,
                 engine: DownloadEngine | None = None) -> None:
        self._config = config
        self._queue = QueueManager(db, lambda: self._config.config.max_concurrent_downloads)
        self._history = HistoryStore(db)
        self._engine = engine
        self._listeners: list[Listener] = []
        self._session_headers: dict[int, dict[str, str]] = {}
        self._lock = threading.RLock()

        recovered = self._queue.recover_interrupted()
        if recovered:
            log.info("Returned %d interrupted download(s) to the queue", len(recovered))
        if engine is None:
            log.info("No download engine attached; queued downloads will wait")
        else:
            engine.bind(self)

    # -- listeners ---------------------------------------------------------

    def add_listener(self, listener: Listener) -> None:
        self._listeners.append(listener)

    def remove_listener(self, listener: Listener) -> None:
        self._listeners.remove(listener)

    def _emit(self, event: ManagerEvent, item: DownloadItem | None = None) -> None:
        for listener in list(self._listeners):
            try:
                listener(event, item)
            except Exception:
                log.exception("Download listener failed on %s", event.value)

    # -- reading -----------------------------------------------------------

    def session_headers(self, download_id: int) -> dict[str, str]:
        """Extra request headers for this run of FIDM (browser cookies)."""
        return dict(self._session_headers.get(download_id, {}))

    @property
    def engine_available(self) -> bool:
        return self._engine is not None

    def items(self, categories: Iterable[Category] | None = None) -> list[DownloadItem]:
        items = self._queue.items()
        if categories is None:
            return items
        wanted = set(categories)
        return [i for i in items if i.category in wanted]

    def get(self, download_id: int) -> DownloadItem:
        return self._queue.get(download_id)

    def queues(self) -> list[DownloadQueue]:
        return self._queue.queues()

    @property
    def default_queue_id(self) -> int:
        return self._queue.default_queue_id

    def transfer_stats(self, download_id: int) -> TransferStats | None:
        if self._engine is None:
            return None
        return self._engine.stats(download_id)

    def stats(self) -> DashboardStats:
        counts = self._queue.counts()
        speed = 0.0
        connections = 0
        if self._engine is not None:
            for item in self._queue.items():
                if item.status is S.DOWNLOADING:
                    live = self._engine.stats(item.id)
                    if live:
                        speed += live.speed
                        connections += live.connections
        total_bytes, total_seconds = self._history.totals()
        return DashboardStats(
            active_downloads=counts[S.DOWNLOADING],
            queued=counts[S.QUEUED],
            paused=counts[S.PAUSED],
            completed=counts[S.COMPLETED],
            failed=counts[S.FAILED],
            current_speed=speed,
            average_speed=(total_bytes / total_seconds) if total_seconds > 0 else None,
            total_downloaded=total_bytes,
            active_connections=connections,
        )

    def daily_activity(self, days: int = 14):
        return self._history.daily_transfer(days)

    def recent_history(self, limit: int = 50) -> list[HistoryEntry]:
        return self._history.recent(limit)

    def default_dir_for(self, category: Category) -> Path:
        cfg = self._config.config
        base = Path(cfg.download_dir).expanduser()
        return base / CATEGORY_FOLDERS[category] if cfg.use_category_folders else base

    def suggest_file_name(self, url: str, mime_type: str | None = None) -> str:
        return ensure_extension(filename_from_url(validate_url(url)), mime_type)

    # -- adding ------------------------------------------------------------

    def add_download(self, url: str, *, file_name: str | None = None,
                     save_dir: str | Path | None = None, queue_id: int | None = None,
                     priority: Priority = Priority.NORMAL, start: bool = True,
                     mime_type: str | None = None, page_url: str | None = None,
                     suggested_name: str | None = None, cookies: str | None = None,
                     user_agent: str | None = None, stream_kind: str | None = None,
                     stream_quality: str | None = None, resolution: str | None = None) -> DownloadItem:
        """Validate and queue a new download.

        ``file_name`` is a name the user chose and is kept as it is.
        ``suggested_name`` (for example from the browser) is used instead of
        the URL's name, but the server's Content-Disposition name may still
        replace it. ``cookies`` (a Cookie header value from the browser) is
        sent with this download's requests, with the browser's ``user_agent``
        (signed media links are often tied to both). Both are kept in memory
        only and never written to disk.

        ``stream_kind`` ("hls" / "dash") makes this a stream download of the
        quality ``stream_quality``; the file is always saved as one video.

        Raises UrlValidationError, PathSecurityError or QueueError with a
        user-readable message when the input is rejected.
        """
        url = validate_url(url)
        if page_url:
            page_url = validate_url(page_url)
        auto_name = not (file_name and file_name.strip())
        if not auto_name:
            name = sanitize_filename(file_name.strip())
        elif suggested_name and suggested_name.strip():
            name = sanitize_filename(suggested_name.strip(), fallback=filename_from_url(url))
        else:
            name = filename_from_url(url)
        if stream_kind is not None:
            if stream_kind not in STREAM_KINDS:
                raise ValueError(f"Unknown stream type: {stream_kind}")
            name = stream_file_name(name, stream_quality)
        else:
            name = ensure_extension(name, mime_type)
        category = categorize(name, mime_type)
        directory = validate_save_dir(save_dir if save_dir else self.default_dir_for(category))

        with self._lock:
            name = unique_filename(directory, name, self._queue.reserved_names(str(directory)))
            item = self._queue.add(DownloadItem(
                url=url,
                file_name=name,
                save_dir=str(directory),
                category=category,
                status=S.QUEUED if start else S.PAUSED,
                priority=Priority(priority),
                queue_id=queue_id,
                mime_type=mime_type,
                page_url=page_url,
                auto_name=auto_name and stream_kind is None,
                stream_kind=stream_kind,
                stream_quality=stream_quality,
                resolution=resolution,
                media_format=stream_kind.upper() if stream_kind else None,
            ))
        extra = {}
        if cookies:
            extra["Cookie"] = cookies
        if user_agent:
            extra["User-Agent"] = user_agent
        if extra:
            self._session_headers[item.id] = extra
        log.info("Added download %d: %s -> %s", item.id, url, item.target_path)
        self._history.record(item.id, item.file_name, HistoryEvent.ADDED, url)
        self._emit(ManagerEvent.ADDED, item)
        self._schedule()
        return item

    # -- state changes -----------------------------------------------------

    def pause(self, ids: Iterable[int]) -> list[DownloadItem]:
        changed = []
        for download_id in ids:
            item = self._safe_get(download_id)
            if item is None or item.status not in (S.QUEUED, S.DOWNLOADING):
                continue
            if item.status is S.DOWNLOADING and self._engine is not None:
                self._engine.stop(download_id)
            changed.append(self._set_status(download_id, S.PAUSED, HistoryEvent.PAUSED))
        self._schedule()
        return [c for c in changed if c]

    def resume(self, ids: Iterable[int]) -> list[DownloadItem]:
        changed = [self._set_status(i, S.QUEUED, HistoryEvent.RESUMED)
                   for i in ids if self._status_is(i, S.PAUSED)]
        self._schedule()
        return [c for c in changed if c]

    def retry(self, ids: Iterable[int]) -> list[DownloadItem]:
        changed = [self._set_status(i, S.QUEUED, HistoryEvent.RETRIED)
                   for i in ids if self._status_is(i, S.FAILED)]
        self._schedule()
        return [c for c in changed if c]

    def pause_all(self) -> list[DownloadItem]:
        return self.pause([i.id for i in self._queue.items()
                           if i.status in (S.QUEUED, S.DOWNLOADING)])

    def resume_all(self) -> list[DownloadItem]:
        return self.resume([i.id for i in self._queue.items() if i.status is S.PAUSED])

    def start_queue(self, queue_id: int) -> list[DownloadItem]:
        """Resume all paused downloads in *queue_id*."""
        return self.resume([i.id for i in self._queue.items()
                            if i.queue_id == queue_id and i.status is S.PAUSED])

    def pause_queue(self, queue_id: int) -> list[DownloadItem]:
        """Pause all active or queued downloads in *queue_id*."""
        return self.pause([i.id for i in self._queue.items()
                           if i.queue_id == queue_id and i.status in (S.QUEUED, S.DOWNLOADING)])

    def remove(self, ids: Iterable[int]) -> list[DownloadItem]:
        """Remove downloads from the list.

        Completed files are never touched. For unfinished downloads, FIDM's
        own partial files (.fidm-part) are deleted.
        """
        removed = []
        for download_id in ids:
            item = self._safe_get(download_id)
            if item is None:
                continue
            if item.status is S.DOWNLOADING:
                if self._engine is not None:
                    self._engine.stop(download_id)
                self._queue.transition(download_id, S.PAUSED)
            if self._engine is not None and item.status is not S.COMPLETED:
                self._engine.discard(item)
            item = self._queue.remove(download_id)
            self._session_headers.pop(download_id, None)
            self._history.record(item.id, item.file_name, HistoryEvent.REMOVED)
            log.info("Removed download %d (%s)", item.id, item.file_name)
            self._emit(ManagerEvent.REMOVED, item)
            removed.append(item)
        self._schedule()
        return removed

    def set_priority(self, ids: Iterable[int], priority: Priority) -> list[DownloadItem]:
        changed = []
        for download_id in ids:
            if self._safe_get(download_id) is None:
                continue
            item = self._queue.set_priority(download_id, priority)
            self._emit(ManagerEvent.UPDATED, item)
            changed.append(item)
        self._schedule()
        return changed

    def move_to_queue(self, ids: Iterable[int], queue_id: int) -> list[DownloadItem]:
        changed = []
        for download_id in ids:
            if self._safe_get(download_id) is None:
                continue
            item = self._queue.move_to_queue(download_id, queue_id)
            self._emit(ManagerEvent.UPDATED, item)
            changed.append(item)
        self._schedule()
        return changed

    # -- queues ------------------------------------------------------------

    def create_queue(self, name: str, max_concurrent: int = 3) -> DownloadQueue:
        queue = self._queue.create_queue(name, max_concurrent)
        self._emit(ManagerEvent.QUEUES_CHANGED)
        return queue

    def rename_queue(self, queue_id: int, name: str) -> DownloadQueue:
        queue = self._queue.rename_queue(queue_id, name)
        self._emit(ManagerEvent.QUEUES_CHANGED)
        return queue

    def set_queue_concurrency(self, queue_id: int, max_concurrent: int) -> DownloadQueue:
        queue = self._queue.set_queue_concurrency(queue_id, max_concurrent)
        self._emit(ManagerEvent.QUEUES_CHANGED)
        self._schedule()
        return queue

    def delete_queue(self, queue_id: int) -> None:
        moved = self._queue.delete_queue(queue_id)
        self._emit(ManagerEvent.QUEUES_CHANGED)
        for download_id in moved:
            self._emit(ManagerEvent.UPDATED, self._queue.get(download_id))

    # -- engine callbacks (called from the engine's thread) ----------------

    def report_progress(self, download_id: int, downloaded: int, total_size: int | None,
                        transferred: int = 0, seconds: float = 0.0) -> None:
        fields = {"downloaded": downloaded}
        if total_size is not None:
            fields["total_size"] = total_size
        item = self._queue.update_fields(download_id, **fields)
        if transferred or seconds:
            self._history.add_transfer(transferred, seconds)
        self._emit(ManagerEvent.UPDATED, item)

    def report_metadata(self, download_id: int, *, file_name: str | None = None,
                        total_size: int | None = None, mime_type: str | None = None,
                        media: dict | None = None) -> DownloadItem:
        """Record what the server told us; returns the updated item.

        A new ``file_name`` is sanitised and made unique. If it changes the
        category and the download is in the old category's default folder,
        it moves to the new category's default folder.
        """
        with self._lock:
            item = self._queue.get(download_id)
            fields: dict = {}
            if total_size is not None and total_size != item.total_size:
                fields["total_size"] = total_size
            for key, value in (media or {}).items():
                if key in ("resolution", "media_format", "video_codec", "audio_codec") and \
                        value and value != getattr(item, key):
                    fields[key] = value
            if mime_type and mime_type != item.mime_type:
                fields["mime_type"] = mime_type
            if file_name and file_name != item.file_name:
                name = sanitize_filename(file_name)
                category = categorize(name, mime_type or item.mime_type)
                directory = Path(item.save_dir)
                if category is not item.category and \
                        directory == self.default_dir_for(item.category).resolve():
                    directory = validate_save_dir(self.default_dir_for(category))
                reserved = self._queue.reserved_names(str(directory))
                if str(directory).casefold() == item.save_dir.casefold():
                    reserved.discard(item.file_name)
                fields.update(file_name=unique_filename(directory, name, reserved),
                              category=category, save_dir=str(directory))
            if not fields:
                return item
            item = self._queue.update_fields(download_id, **fields)
        self._emit(ManagerEvent.UPDATED, item)
        return item

    def report_completed(self, download_id: int) -> None:
        self._set_status(download_id, S.COMPLETED, HistoryEvent.COMPLETED)
        self._schedule()

    def report_failed(self, download_id: int, error: str) -> None:
        self._set_status(download_id, S.FAILED, HistoryEvent.FAILED, error=error)
        self._schedule()

    def start_queued(self) -> None:
        """Start queued downloads as far as the limits allow (e.g. at startup)."""
        self._schedule()

    def shutdown(self) -> None:
        """Stop running transfers; they are resumed on the next start."""
        if self._engine is None:
            return
        for item in self._queue.items():
            if item.status is S.DOWNLOADING:
                self._engine.stop(item.id)

    # -- internals ---------------------------------------------------------

    def _schedule(self) -> None:
        if self._engine is None:
            return
        with self._lock:
            for item in self._queue.runnable():
                started = self._set_status(item.id, S.DOWNLOADING, HistoryEvent.STARTED)
                if started is None:
                    continue
                try:
                    self._engine.start(started)
                except Exception as exc:
                    log.exception("Engine failed to start download %d", item.id)
                    self._set_status(item.id, S.FAILED, HistoryEvent.FAILED, error=str(exc))

    def _set_status(self, download_id: int, status: DownloadStatus, event: HistoryEvent,
                    *, error: str | None = None) -> DownloadItem | None:
        try:
            item = self._queue.transition(download_id, status, error=error)
        except QueueError as exc:
            log.warning("%s", exc)
            return None
        self._history.record(item.id, item.file_name, event, error)
        self._emit(ManagerEvent.UPDATED, item)
        return item

    def _safe_get(self, download_id: int) -> DownloadItem | None:
        try:
            return self._queue.get(download_id)
        except QueueError:
            log.warning("Ignoring unknown download id %s", download_id)
            return None

    def _status_is(self, download_id: int, status: DownloadStatus) -> bool:
        item = self._safe_get(download_id)
        return item is not None and item.status is status
