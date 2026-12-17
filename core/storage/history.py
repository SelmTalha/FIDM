"""Download history: an event log plus per-day transfer totals.

History rows are kept when a download is removed from the list, so the
dashboard's totals and activity chart stay accurate.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import Enum

from core.storage.database import Database


class HistoryEvent(str, Enum):
    ADDED = "added"
    STARTED = "started"
    PAUSED = "paused"
    RESUMED = "resumed"
    RETRIED = "retried"
    COMPLETED = "completed"
    FAILED = "failed"
    REMOVED = "removed"

    @property
    def label(self) -> str:
        return self.value.capitalize()


@dataclass(frozen=True)
class HistoryEntry:
    download_id: int | None
    file_name: str
    event: HistoryEvent
    detail: str | None
    created_at: float


class HistoryStore:
    def __init__(self, db: Database) -> None:
        self._db = db

    def record(self, download_id: int | None, file_name: str, event: HistoryEvent,
               detail: str | None = None, when: float | None = None) -> None:
        self._db.execute(
            "INSERT INTO history_events (download_id, file_name, event, detail, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (download_id, file_name, event.value, detail, when if when is not None else time.time()),
        )

    def recent(self, limit: int = 50) -> list[HistoryEntry]:
        rows = self._db.query(
            "SELECT * FROM history_events ORDER BY created_at DESC, id DESC LIMIT ?", (limit,)
        )
        return [
            HistoryEntry(r["download_id"], r["file_name"], HistoryEvent(r["event"]),
                         r["detail"], r["created_at"])
            for r in rows
        ]

    def add_transfer(self, n_bytes: int, seconds: float, when: float | None = None) -> None:
        """Add transferred bytes and active transfer time to the day of ``when``."""
        if n_bytes < 0 or seconds < 0:
            raise ValueError("Transfer amounts cannot be negative.")
        day = datetime.fromtimestamp(when if when is not None else time.time()).date().isoformat()
        self._db.execute(
            "INSERT INTO daily_transfer (day, bytes, seconds) VALUES (?, ?, ?) "
            "ON CONFLICT(day) DO UPDATE SET bytes = bytes + excluded.bytes, "
            "seconds = seconds + excluded.seconds",
            (day, n_bytes, seconds),
        )

    def daily_transfer(self, days: int = 14, today: date | None = None) -> list[tuple[date, int]]:
        """Bytes per day for the last ``days`` days (oldest first, zeros filled in)."""
        today = today or date.today()
        start = today - timedelta(days=days - 1)
        rows = self._db.query(
            "SELECT day, bytes FROM daily_transfer WHERE day >= ? AND day <= ?",
            (start.isoformat(), today.isoformat()),
        )
        by_day = {r["day"]: int(r["bytes"]) for r in rows}
        return [
            (start + timedelta(days=i), by_day.get((start + timedelta(days=i)).isoformat(), 0))
            for i in range(days)
        ]

    def totals(self) -> tuple[int, float]:
        """(total bytes, total active seconds) over all recorded history."""
        row = self._db.query_one(
            "SELECT COALESCE(SUM(bytes), 0) AS b, COALESCE(SUM(seconds), 0) AS s FROM daily_transfer"
        )
        return int(row["b"]), float(row["s"])
