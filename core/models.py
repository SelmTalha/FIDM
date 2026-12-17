"""Plain data types shared by the core and the UI."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import Enum, IntEnum
from pathlib import Path


class DownloadStatus(str, Enum):
    QUEUED = "queued"
    DOWNLOADING = "downloading"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"

    @property
    def label(self) -> str:
        return self.value.capitalize()


class Priority(IntEnum):
    LOW = 0
    NORMAL = 1
    HIGH = 2

    @property
    def label(self) -> str:
        return self.name.capitalize()


class Category(str, Enum):
    VIDEO = "video"
    AUDIO = "audio"
    DOCUMENT = "document"
    ARCHIVE = "archive"
    PROGRAM = "program"
    IMAGE = "image"
    OTHER = "other"

    @property
    def label(self) -> str:
        return {
            Category.VIDEO: "Video",
            Category.AUDIO: "Audio",
            Category.DOCUMENT: "Document",
            Category.ARCHIVE: "Archive",
            Category.PROGRAM: "Program",
            Category.IMAGE: "Image",
            Category.OTHER: "Other",
        }[self]


@dataclass
class DownloadItem:
    url: str
    file_name: str
    save_dir: str
    category: Category = Category.OTHER
    status: DownloadStatus = DownloadStatus.QUEUED
    priority: Priority = Priority.NORMAL
    queue_id: int | None = None
    total_size: int | None = None  # None while the size is unknown
    downloaded: int = 0
    mime_type: str | None = None
    page_url: str | None = None
    # Media properties: filled by media analysis (Phase 4); None when unknown.
    resolution: str | None = None
    media_format: str | None = None
    video_codec: str | None = None
    audio_codec: str | None = None
    error: str | None = None
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    completed_at: float | None = None
    auto_name: bool = False  # True: FIDM picked the name and may refine it from the server
    # Adaptive streams (Phase 4): "hls" or "dash", and the chosen quality id
    # ("1080p", "audio", ...). None for an ordinary file download.
    stream_kind: str | None = None
    stream_quality: str | None = None
    id: int | None = None

    @property
    def target_path(self) -> Path:
        return Path(self.save_dir) / self.file_name

    @property
    def progress(self) -> float | None:
        """Fraction in [0, 1], or None when the total size is unknown."""
        if self.status is DownloadStatus.COMPLETED:
            return 1.0
        if not self.total_size:
            return None
        return min(self.downloaded / self.total_size, 1.0)


@dataclass
class DownloadQueue:
    id: int
    name: str
    max_concurrent: int
    created_at: float


@dataclass(frozen=True)
class TransferStats:
    """Live transfer figures for one running download (reported by the engine)."""

    speed: float = 0.0  # bytes per second
    eta_seconds: float | None = None
    connections: int = 0


@dataclass(frozen=True)
class DashboardStats:
    active_downloads: int
    queued: int
    paused: int
    completed: int
    failed: int
    current_speed: float  # bytes per second, summed over running downloads
    average_speed: float | None  # over all recorded transfer time; None if none yet
    total_downloaded: int
    active_connections: int
