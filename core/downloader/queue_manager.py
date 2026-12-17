"""Download queues: status state machine, priorities and scheduling order.

The QueueManager is the single owner of every DownloadItem's state. It keeps
an in-memory copy for fast reads and writes every change through to SQLite.
Callers always receive copies, so nothing outside can mutate its state.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import Counter
from dataclasses import replace
from typing import Callable

from core.models import DownloadItem, DownloadQueue, DownloadStatus, Priority
from core.storage.database import Database, DatabaseError

log = logging.getLogger(__name__)

S = DownloadStatus
ALLOWED_TRANSITIONS: dict[DownloadStatus, frozenset[DownloadStatus]] = {
    S.QUEUED: frozenset({S.DOWNLOADING, S.PAUSED, S.FAILED}),
    S.DOWNLOADING: frozenset({S.QUEUED, S.PAUSED, S.COMPLETED, S.FAILED}),
    S.PAUSED: frozenset({S.QUEUED}),
    S.FAILED: frozenset({S.QUEUED}),
    S.COMPLETED: frozenset(),
}

DEFAULT_QUEUE_NAME = "Main Queue"
QUEUE_CONCURRENCY_RANGE = (1, 16)


class QueueError(ValueError):
    """An operation that is not allowed in the current state (user-readable)."""


class InvalidTransition(QueueError):
    pass


class QueueManager:
    def __init__(self, db: Database, global_limit: Callable[[], int]) -> None:
        self._db = db
        self._global_limit = global_limit
        self._lock = threading.RLock()
        self._items: dict[int, DownloadItem] = {i.id: i for i in db.list_downloads()}
        self._queues: dict[int, DownloadQueue] = {q.id: q for q in db.list_queues()}
        if not self._queues:
            queue_id = db.insert_queue(DEFAULT_QUEUE_NAME, 3)
            self._queues = {q.id: q for q in db.list_queues()}
            log.info("Created default queue %r (id %d)", DEFAULT_QUEUE_NAME, queue_id)
        self._default_queue_id = min(self._queues)

    # -- reading -----------------------------------------------------------

    @property
    def default_queue_id(self) -> int:
        return self._default_queue_id

    def items(self) -> list[DownloadItem]:
        with self._lock:
            return [replace(i) for i in sorted(self._items.values(), key=lambda i: i.id)]

    def get(self, download_id: int) -> DownloadItem:
        with self._lock:
            return replace(self._require(download_id))

    def queues(self) -> list[DownloadQueue]:
        with self._lock:
            return [replace(q) for q in sorted(self._queues.values(), key=lambda q: q.id)]

    def counts(self) -> Counter:
        with self._lock:
            return Counter(i.status for i in self._items.values())

    def reserved_names(self, save_dir: str) -> set[str]:
        """File names claimed by downloads in ``save_dir`` (folder compared case-insensitively)."""
        target = save_dir.casefold()
        with self._lock:
            return {i.file_name for i in self._items.values() if i.save_dir.casefold() == target}

    # -- items -------------------------------------------------------------

    def add(self, item: DownloadItem) -> DownloadItem:
        if item.id is not None:
            raise QueueError("Item is already stored.")
        with self._lock:
            if item.queue_id is None:
                item = replace(item, queue_id=self._default_queue_id)
            elif item.queue_id not in self._queues:
                raise QueueError(f"Queue {item.queue_id} does not exist.")
            now = time.time()
            item = replace(item, created_at=now, updated_at=now)
            item.id = self._db.insert_download(item)
            self._items[item.id] = item
            return replace(item)

    def transition(self, download_id: int, new_status: DownloadStatus,
                   *, error: str | None = None) -> DownloadItem:
        with self._lock:
            item = self._require(download_id)
            if new_status not in ALLOWED_TRANSITIONS[item.status]:
                raise InvalidTransition(
                    f"Cannot change '{item.file_name}' from {item.status.label} to {new_status.label}."
                )
            changes: dict = {"status": new_status, "updated_at": time.time()}
            if new_status is S.FAILED:
                changes["error"] = error or "Unknown error"
            elif item.error is not None:
                changes["error"] = None
            if new_status is S.COMPLETED:
                changes["completed_at"] = changes["updated_at"]
            return self._apply(item, changes)

    def update_fields(self, download_id: int, **fields) -> DownloadItem:
        """Change non-status fields (progress, size, media properties, ...)."""
        if "status" in fields:
            raise QueueError("Use transition() to change the status.")
        with self._lock:
            item = self._require(download_id)
            fields["updated_at"] = time.time()
            return self._apply(item, fields)

    def set_priority(self, download_id: int, priority: Priority) -> DownloadItem:
        return self.update_fields(download_id, priority=Priority(priority))

    def move_to_queue(self, download_id: int, queue_id: int) -> DownloadItem:
        with self._lock:
            if queue_id not in self._queues:
                raise QueueError(f"Queue {queue_id} does not exist.")
            return self.update_fields(download_id, queue_id=queue_id)

    def remove(self, download_id: int) -> DownloadItem:
        with self._lock:
            item = self._require(download_id)
            if item.status is S.DOWNLOADING:
                raise QueueError(f"Pause '{item.file_name}' before removing it.")
            self._db.delete_download(download_id)
            del self._items[download_id]
            return replace(item)

    def recover_interrupted(self) -> list[int]:
        """Return downloads left 'downloading' by a crash or exit to the queue."""
        recovered = []
        with self._lock:
            for item in list(self._items.values()):
                if item.status is S.DOWNLOADING:
                    self._apply(item, {"status": S.QUEUED, "updated_at": time.time()})
                    recovered.append(item.id)
        return recovered

    def runnable(self) -> list[DownloadItem]:
        """Queued downloads that may start now, in start order.

        Order: higher priority first, then oldest first. Limits: the global
        maximum of simultaneous downloads and each queue's own maximum.
        """
        with self._lock:
            active = [i for i in self._items.values() if i.status is S.DOWNLOADING]
            free_global = self._global_limit() - len(active)
            per_queue = Counter(i.queue_id for i in active)
            candidates = sorted(
                (i for i in self._items.values() if i.status is S.QUEUED),
                key=lambda i: (-int(i.priority), i.created_at, i.id),
            )
            chosen: list[DownloadItem] = []
            for item in candidates:
                if free_global <= 0:
                    break
                queue = self._queues.get(item.queue_id) or self._queues[self._default_queue_id]
                if per_queue[queue.id] >= queue.max_concurrent:
                    continue
                chosen.append(replace(item))
                per_queue[queue.id] += 1
                free_global -= 1
            return chosen

    # -- queues ------------------------------------------------------------

    def create_queue(self, name: str, max_concurrent: int = 3) -> DownloadQueue:
        name = self._check_queue_name(name)
        max_concurrent = self._check_concurrency(max_concurrent)
        with self._lock:
            try:
                queue_id = self._db.insert_queue(name, max_concurrent)
            except DatabaseError as exc:
                raise QueueError(str(exc)) from exc
            self._queues = {q.id: q for q in self._db.list_queues()}
            return replace(self._queues[queue_id])

    def rename_queue(self, queue_id: int, name: str) -> DownloadQueue:
        name = self._check_queue_name(name)
        with self._lock:
            self._require_queue(queue_id)
            try:
                self._db.update_queue(queue_id, name=name)
            except DatabaseError as exc:
                raise QueueError(str(exc)) from exc
            self._queues[queue_id].name = name
            return replace(self._queues[queue_id])

    def set_queue_concurrency(self, queue_id: int, max_concurrent: int) -> DownloadQueue:
        max_concurrent = self._check_concurrency(max_concurrent)
        with self._lock:
            self._require_queue(queue_id)
            self._db.update_queue(queue_id, max_concurrent=max_concurrent)
            self._queues[queue_id].max_concurrent = max_concurrent
            return replace(self._queues[queue_id])

    def delete_queue(self, queue_id: int) -> list[int]:
        """Delete a queue; its downloads move to the default queue. Returns their ids."""
        with self._lock:
            self._require_queue(queue_id)
            if queue_id == self._default_queue_id:
                raise QueueError(f"The default queue '{DEFAULT_QUEUE_NAME}' cannot be deleted.")
            self._db.delete_queue(queue_id, move_to=self._default_queue_id)
            del self._queues[queue_id]
            moved = []
            for item in self._items.values():
                if item.queue_id == queue_id:
                    item.queue_id = self._default_queue_id
                    moved.append(item.id)
            return moved

    # -- internals ---------------------------------------------------------

    def _require(self, download_id: int) -> DownloadItem:
        try:
            return self._items[download_id]
        except KeyError:
            raise QueueError(f"Download {download_id} does not exist.") from None

    def _require_queue(self, queue_id: int) -> DownloadQueue:
        try:
            return self._queues[queue_id]
        except KeyError:
            raise QueueError(f"Queue {queue_id} does not exist.") from None

    def _apply(self, item: DownloadItem, changes: dict) -> DownloadItem:
        self._db.update_download(item.id, **changes)
        updated = replace(item, **changes)
        self._items[item.id] = updated
        return replace(updated)

    @staticmethod
    def _check_queue_name(name: str) -> str:
        name = (name or "").strip()
        if not name:
            raise QueueError("A queue needs a name.")
        if len(name) > 60:
            raise QueueError("Queue names can be at most 60 characters.")
        return name

    @staticmethod
    def _check_concurrency(value: int) -> int:
        low, high = QUEUE_CONCURRENCY_RANGE
        if not low <= int(value) <= high:
            raise QueueError(f"Simultaneous downloads must be between {low} and {high}.")
        return int(value)
