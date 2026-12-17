"""SQLite persistence for downloads and queues.

One connection is shared by all threads and guarded by a re-entrant lock.
The schema is versioned; ``MIGRATIONS`` maps a version number to the SQL
that upgrades the previous version to it, so later phases can add columns
without losing user data.
"""

from __future__ import annotations

import logging
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from core.models import Category, DownloadItem, DownloadQueue, DownloadStatus, Priority

log = logging.getLogger(__name__)

MIGRATIONS: dict[int, list[str]] = {
    1: [
        """
        CREATE TABLE queues (
            id             INTEGER PRIMARY KEY AUTOINCREMENT,
            name           TEXT    NOT NULL UNIQUE COLLATE NOCASE,
            max_concurrent INTEGER NOT NULL DEFAULT 3,
            created_at     REAL    NOT NULL
        )
        """,
        """
        CREATE TABLE downloads (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            url          TEXT    NOT NULL,
            file_name    TEXT    NOT NULL,
            save_dir     TEXT    NOT NULL,
            category     TEXT    NOT NULL,
            status       TEXT    NOT NULL,
            priority     INTEGER NOT NULL DEFAULT 1,
            queue_id     INTEGER REFERENCES queues(id) ON DELETE SET NULL,
            total_size   INTEGER,
            downloaded   INTEGER NOT NULL DEFAULT 0,
            mime_type    TEXT,
            page_url     TEXT,
            resolution   TEXT,
            media_format TEXT,
            video_codec  TEXT,
            audio_codec  TEXT,
            error        TEXT,
            created_at   REAL    NOT NULL,
            updated_at   REAL    NOT NULL,
            completed_at REAL
        )
        """,
        "CREATE INDEX idx_downloads_status ON downloads(status)",
        """
        CREATE TABLE history_events (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            download_id INTEGER,
            file_name   TEXT    NOT NULL,
            event       TEXT    NOT NULL,
            detail      TEXT,
            created_at  REAL    NOT NULL
        )
        """,
        "CREATE INDEX idx_history_created ON history_events(created_at)",
        """
        CREATE TABLE daily_transfer (
            day     TEXT PRIMARY KEY,
            bytes   INTEGER NOT NULL DEFAULT 0,
            seconds REAL    NOT NULL DEFAULT 0
        )
        """,
    ],
    # Phase 2: remember whether FIDM chose the file name (and may improve it
    # from the server's Content-Disposition) or the user typed it.
    2: [
        "ALTER TABLE downloads ADD COLUMN auto_name INTEGER NOT NULL DEFAULT 0",
    ],
    # Phase 4: HLS / DASH downloads and their chosen quality.
    3: [
        "ALTER TABLE downloads ADD COLUMN stream_kind TEXT",
        "ALTER TABLE downloads ADD COLUMN stream_quality TEXT",
    ],
}
SCHEMA_VERSION = max(MIGRATIONS)

# Columns of `downloads` that may be written through update_download().
_DOWNLOAD_COLUMNS = (
    "url", "file_name", "save_dir", "category", "status", "priority", "queue_id",
    "total_size", "downloaded", "mime_type", "page_url", "resolution",
    "media_format", "video_codec", "audio_codec", "error", "created_at",
    "updated_at", "completed_at", "auto_name", "stream_kind", "stream_quality",
)


class DatabaseError(RuntimeError):
    pass


def _to_db(value: Any) -> Any:
    if isinstance(value, (DownloadStatus, Category)):
        return value.value
    if isinstance(value, (Priority, bool)):
        return int(value)
    return value


def _row_to_item(row: sqlite3.Row) -> DownloadItem:
    return DownloadItem(
        id=row["id"],
        url=row["url"],
        file_name=row["file_name"],
        save_dir=row["save_dir"],
        category=Category(row["category"]),
        status=DownloadStatus(row["status"]),
        priority=Priority(row["priority"]),
        queue_id=row["queue_id"],
        total_size=row["total_size"],
        downloaded=row["downloaded"],
        mime_type=row["mime_type"],
        page_url=row["page_url"],
        resolution=row["resolution"],
        media_format=row["media_format"],
        video_codec=row["video_codec"],
        audio_codec=row["audio_codec"],
        error=row["error"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        completed_at=row["completed_at"],
        auto_name=bool(row["auto_name"]),
        stream_kind=row["stream_kind"],
        stream_quality=row["stream_quality"],
    )


def _row_to_queue(row: sqlite3.Row) -> DownloadQueue:
    return DownloadQueue(
        id=row["id"],
        name=row["name"],
        max_concurrent=row["max_concurrent"],
        created_at=row["created_at"],
    )


class Database:
    def __init__(self, path: str | Path) -> None:
        self._path = str(path)
        self._lock = threading.RLock()
        try:
            self._conn = sqlite3.connect(
                self._path, check_same_thread=False, isolation_level=None, timeout=10
            )
        except sqlite3.Error as exc:
            raise DatabaseError(f"Cannot open database {self._path}: {exc}") from exc
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        if self._path != ":memory:":
            self._conn.execute("PRAGMA journal_mode = WAL")
            self._conn.execute("PRAGMA synchronous = NORMAL")
        self._migrate()

    # -- low-level helpers -------------------------------------------------

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                yield self._conn
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise
            else:
                self._conn.execute("COMMIT")

    def execute(self, sql: str, params: tuple | dict = ()) -> sqlite3.Cursor:
        with self._lock:
            return self._conn.execute(sql, params)

    def query(self, sql: str, params: tuple | dict = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self._conn.execute(sql, params).fetchall()

    def query_one(self, sql: str, params: tuple | dict = ()) -> sqlite3.Row | None:
        with self._lock:
            return self._conn.execute(sql, params).fetchone()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    @property
    def schema_version(self) -> int:
        row = self.query_one("SELECT version FROM schema_version")
        return int(row["version"]) if row else 0

    def _migrate(self) -> None:
        with self._lock:
            self._conn.execute(
                "CREATE TABLE IF NOT EXISTS schema_version (version INTEGER NOT NULL)"
            )
            current = self.schema_version
            if current > SCHEMA_VERSION:
                raise DatabaseError(
                    f"The database was created by a newer FIDM (schema {current}); "
                    f"this version understands schema {SCHEMA_VERSION}."
                )
            for version in sorted(v for v in MIGRATIONS if v > current):
                log.info("Migrating database to schema version %d", version)
                with self.transaction() as conn:
                    for statement in MIGRATIONS[version]:
                        conn.execute(statement)
                    conn.execute("DELETE FROM schema_version")
                    conn.execute("INSERT INTO schema_version (version) VALUES (?)", (version,))

    # -- downloads ---------------------------------------------------------

    def insert_download(self, item: DownloadItem) -> int:
        columns = [c for c in _DOWNLOAD_COLUMNS]
        values = [_to_db(getattr(item, c)) for c in columns]
        placeholders = ", ".join("?" for _ in columns)
        cursor = self.execute(
            f"INSERT INTO downloads ({', '.join(columns)}) VALUES ({placeholders})", tuple(values)
        )
        return int(cursor.lastrowid)

    def update_download(self, download_id: int, **fields: Any) -> None:
        if not fields:
            return
        unknown = set(fields) - set(_DOWNLOAD_COLUMNS)
        if unknown:
            raise KeyError(f"Unknown download column(s): {', '.join(sorted(unknown))}")
        fields.setdefault("updated_at", time.time())
        assignments = ", ".join(f"{name} = ?" for name in fields)
        params = tuple(_to_db(v) for v in fields.values()) + (download_id,)
        self.execute(f"UPDATE downloads SET {assignments} WHERE id = ?", params)

    def get_download(self, download_id: int) -> DownloadItem | None:
        row = self.query_one("SELECT * FROM downloads WHERE id = ?", (download_id,))
        return _row_to_item(row) if row else None

    def list_downloads(self) -> list[DownloadItem]:
        return [_row_to_item(r) for r in self.query("SELECT * FROM downloads ORDER BY id")]

    def delete_download(self, download_id: int) -> None:
        self.execute("DELETE FROM downloads WHERE id = ?", (download_id,))

    # -- queues ------------------------------------------------------------

    def insert_queue(self, name: str, max_concurrent: int) -> int:
        try:
            cursor = self.execute(
                "INSERT INTO queues (name, max_concurrent, created_at) VALUES (?, ?, ?)",
                (name, max_concurrent, time.time()),
            )
        except sqlite3.IntegrityError as exc:
            raise DatabaseError(f"A queue named {name!r} already exists.") from exc
        return int(cursor.lastrowid)

    def list_queues(self) -> list[DownloadQueue]:
        return [_row_to_queue(r) for r in self.query("SELECT * FROM queues ORDER BY id")]

    def update_queue(self, queue_id: int, *, name: str | None = None,
                     max_concurrent: int | None = None) -> None:
        try:
            if name is not None:
                self.execute("UPDATE queues SET name = ? WHERE id = ?", (name, queue_id))
            if max_concurrent is not None:
                self.execute(
                    "UPDATE queues SET max_concurrent = ? WHERE id = ?", (max_concurrent, queue_id)
                )
        except sqlite3.IntegrityError as exc:
            raise DatabaseError(f"A queue named {name!r} already exists.") from exc

    def delete_queue(self, queue_id: int, move_to: int) -> None:
        """Delete a queue, moving its downloads to queue ``move_to``."""
        with self.transaction() as conn:
            conn.execute("UPDATE downloads SET queue_id = ? WHERE queue_id = ?", (move_to, queue_id))
            conn.execute("DELETE FROM queues WHERE id = ?", (queue_id,))
