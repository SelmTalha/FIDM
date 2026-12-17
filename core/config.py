"""Central configuration system.

The configuration is a frozen dataclass persisted as JSON. Every component
reads settings through a single ``ConfigManager`` and changes them with
``ConfigManager.update``, which validates, saves atomically and notifies
listeners.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
import threading
from dataclasses import asdict, dataclass, fields, replace
from pathlib import Path
from typing import Any, Callable

from core.paths import default_download_dir

log = logging.getLogger(__name__)

LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR")
LANGUAGES = ("en", "tr")

# Inclusive limits for numeric settings.
LIMITS: dict[str, tuple[int, int]] = {
    "max_concurrent_downloads": (1, 16),
    "connections_per_download": (1, 32),
    "speed_limit_kbps": (0, 1_000_000),
}


@dataclass(frozen=True)
class AppConfig:
    download_dir: str = str(default_download_dir())
    use_category_folders: bool = True
    max_concurrent_downloads: int = 3
    connections_per_download: int = 8
    speed_limit_kbps: int = 0  # 0 = unlimited
    confirm_delete: bool = True
    log_level: str = "INFO"
    window_geometry: str = ""
    last_page: str = "all"
    language: str = "en"
    close_to_tray: bool = True  # closing the window keeps FIDM running in the tray
    start_with_windows: bool = False
    ffmpeg_path: str = ""  # empty: FIDM looks for ffmpeg.exe itself
    check_updates: bool = True  # ask GitHub for a newer FIDM when FIDM starts

    def validated(self) -> "AppConfig":
        """Return a copy with every value forced into its allowed range."""
        changes: dict[str, Any] = {}
        for name, (low, high) in LIMITS.items():
            value = getattr(self, name)
            clamped = min(max(value, low), high)
            if clamped != value:
                changes[name] = clamped
        if self.log_level.upper() not in LOG_LEVELS:
            changes["log_level"] = "INFO"
        elif self.log_level != self.log_level.upper():
            changes["log_level"] = self.log_level.upper()
        if self.language not in LANGUAGES:
            changes["language"] = "en"
        if not self.download_dir.strip():
            changes["download_dir"] = str(default_download_dir())
        return replace(self, **changes) if changes else self


ConfigListener = Callable[[AppConfig, AppConfig], None]


class ConfigManager:
    """Loads, validates, saves and broadcasts the application configuration."""

    def __init__(self, path: Path) -> None:
        self._path = Path(path)
        self._lock = threading.Lock()
        self._listeners: list[ConfigListener] = []
        self._config = self._load()

    @property
    def path(self) -> Path:
        return self._path

    @property
    def config(self) -> AppConfig:
        return self._config

    def add_listener(self, listener: ConfigListener) -> None:
        """Register ``listener(old, new)``, called after every effective change."""
        self._listeners.append(listener)

    def update(self, **changes: Any) -> AppConfig:
        known = {f.name for f in fields(AppConfig)}
        unknown = set(changes) - known
        if unknown:
            raise KeyError(f"Unknown setting(s): {', '.join(sorted(unknown))}")
        with self._lock:
            old = self._config
            new = replace(old, **changes).validated()
            if new == old:
                return old
            self._config = new
            self._write(new)
        for listener in list(self._listeners):
            try:
                listener(old, new)
            except Exception:  # a broken listener must not break saving
                log.exception("Configuration listener failed")
        return new

    # -- persistence -------------------------------------------------------

    def _load(self) -> AppConfig:
        defaults = AppConfig()
        if not self._path.exists():
            log.info("No configuration file at %s; using defaults", self._path)
            self._write(defaults)
            return defaults
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError("top-level JSON value is not an object")
        except (OSError, ValueError) as exc:
            backup = self._path.with_suffix(".corrupt.json")
            log.error("Configuration file is unreadable (%s); moved to %s", exc, backup)
            try:
                os.replace(self._path, backup)
            except OSError:
                log.exception("Could not move the broken configuration file")
            self._write(defaults)
            return defaults

        values: dict[str, Any] = {}
        for f in fields(AppConfig):
            if f.name not in data:
                continue
            value = data[f.name]
            expected = type(getattr(defaults, f.name))
            # bool is a subclass of int, so compare exact types.
            if type(value) is not expected:
                log.warning(
                    "Setting %r has type %s, expected %s; using default",
                    f.name, type(value).__name__, expected.__name__,
                )
                continue
            values[f.name] = value
        config = replace(defaults, **values).validated()
        return config

    def _write(self, config: AppConfig) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(asdict(config), indent=2, ensure_ascii=False)
        fd, tmp = tempfile.mkstemp(prefix="config-", suffix=".tmp", dir=self._path.parent)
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
