"""Time-based queue scheduler (Phase 5).

Persists per-queue schedules in ``schedules.json`` inside FIDM's data folder
and starts or pauses queues when the configured local time arrives.
"""

from __future__ import annotations

import json
import logging
import os
import re
import tempfile
import threading
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from core.downloader.download_manager import DownloadManager

log = logging.getLogger(__name__)

_TIME_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
ALL_WEEKDAYS = (0, 1, 2, 3, 4, 5, 6)  # Monday=0 .. Sunday=6


def _valid_time(value: str, fallback: str) -> str:
    value = str(value or "").strip()
    return value if _TIME_RE.match(value) else fallback


def _valid_weekdays(days) -> tuple[int, ...]:
    if not isinstance(days, (list, tuple, set)):
        return ALL_WEEKDAYS
    cleaned = sorted({int(d) for d in days if isinstance(d, int) and not isinstance(d, bool) and 0 <= d <= 6})
    return tuple(cleaned)


@dataclass(frozen=True)
class QueueSchedule:
    queue_id: int
    enabled: bool = False
    start_time: str = "02:00"
    stop_enabled: bool = False
    stop_time: str = "07:00"
    weekdays: tuple[int, ...] = ALL_WEEKDAYS

    def normalized(self) -> "QueueSchedule":
        return QueueSchedule(
            queue_id=int(self.queue_id),
            enabled=bool(self.enabled),
            start_time=_valid_time(self.start_time, "02:00"),
            stop_enabled=bool(self.stop_enabled),
            stop_time=_valid_time(self.stop_time, "07:00"),
            weekdays=_valid_weekdays(self.weekdays),
        )

    def to_dict(self) -> dict:
        return {
            "queue_id": self.queue_id,
            "enabled": self.enabled,
            "start_time": self.start_time,
            "stop_enabled": self.stop_enabled,
            "stop_time": self.stop_time,
            "weekdays": list(self.weekdays),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "QueueSchedule":
        return cls(
            queue_id=int(data["queue_id"]),
            enabled=bool(data.get("enabled", False)),
            start_time=str(data.get("start_time", "02:00")),
            stop_enabled=bool(data.get("stop_enabled", False)),
            stop_time=str(data.get("stop_time", "07:00")),
            weekdays=_valid_weekdays(data.get("weekdays", ALL_WEEKDAYS)),
        ).normalized()


class ScheduleManager:
    """Loads, saves and evaluates queue schedules against the local clock."""

    def __init__(self, path: Path, manager: "DownloadManager") -> None:
        self._path = Path(path)
        self._manager = manager
        self._lock = threading.Lock()
        self._schedules: dict[int, QueueSchedule] = self._load()
        self._fired: dict[tuple[int, str], str] = {}  # (queue_id, "start"|"stop") -> "YYYY-MM-DD HH:MM"

    def all(self) -> list[QueueSchedule]:
        with self._lock:
            return sorted(self._schedules.values(), key=lambda s: s.queue_id)

    def get(self, queue_id: int) -> QueueSchedule:
        with self._lock:
            return self._schedules.get(queue_id, QueueSchedule(queue_id=queue_id))

    def save(self, schedule: QueueSchedule) -> QueueSchedule:
        norm = schedule.normalized()
        with self._lock:
            self._schedules[norm.queue_id] = norm
            self._write()
        return norm

    def remove(self, queue_id: int) -> None:
        with self._lock:
            if queue_id in self._schedules:
                del self._schedules[queue_id]
                self._write()

    def tick(self, now: datetime | None = None) -> list[tuple[int, str]]:
        """Evaluate all enabled schedules at *now*; returns triggered (queue_id, action) pairs."""
        now = now or datetime.now()
        weekday = now.weekday()
        hhmm = now.strftime("%H:%M")
        stamp = now.strftime("%Y-%m-%d %H:%M")
        triggered: list[tuple[int, str]] = []

        with self._lock:
            schedules = list(self._schedules.values())

        for sched in schedules:
            if not sched.enabled or weekday not in sched.weekdays:
                continue
            if hhmm == sched.start_time and self._fired.get((sched.queue_id, "start")) != stamp:
                self._fired[(sched.queue_id, "start")] = stamp
                log.info("Scheduler starting queue %d at %s", sched.queue_id, hhmm)
                self._manager.start_queue(sched.queue_id)
                triggered.append((sched.queue_id, "start"))
            if sched.stop_enabled and hhmm == sched.stop_time and self._fired.get((sched.queue_id, "stop")) != stamp:
                self._fired[(sched.queue_id, "stop")] = stamp
                log.info("Scheduler pausing queue %d at %s", sched.queue_id, hhmm)
                self._manager.pause_queue(sched.queue_id)
                triggered.append((sched.queue_id, "stop"))

        return triggered

    # -- persistence -------------------------------------------------------

    def _load(self) -> dict[int, QueueSchedule]:
        if not self._path.exists():
            return {}
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            if not isinstance(raw, list):
                return {}
            result: dict[int, QueueSchedule] = {}
            for entry in raw:
                if isinstance(entry, dict) and isinstance(entry.get("queue_id"), int):
                    sched = QueueSchedule.from_dict(entry)
                    result[sched.queue_id] = sched
            return result
        except (OSError, ValueError, KeyError, TypeError):
            log.warning("Could not read schedules file %s; starting empty", self._path)
            return {}

    def _write(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps([s.to_dict() for s in sorted(self._schedules.values(), key=lambda s: s.queue_id)],
                             indent=2, ensure_ascii=False)
        fd, tmp = tempfile.mkstemp(prefix="schedules-", suffix=".tmp", dir=self._path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(payload)
            os.replace(tmp, self._path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
