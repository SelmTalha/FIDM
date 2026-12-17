"""Human-readable formatting of sizes, speeds, durations and times."""

from __future__ import annotations

from desktop.i18n import tr

import time
from datetime import datetime

DASH = "—"
_UNITS = ("B", "KB", "MB", "GB", "TB")


def human_size(n_bytes: int | float | None) -> str:
    if n_bytes is None:
        return DASH
    value = float(n_bytes)
    for unit in _UNITS:
        if abs(value) < 1024 or unit == _UNITS[-1]:
            if unit == "B":
                return f"{int(value)} B"
            return f"{value:.1f} {unit}" if value < 100 else f"{value:.0f} {unit}"
        value /= 1024
    return DASH  # unreachable


def human_speed(bytes_per_second: float | None) -> str:
    if not bytes_per_second:
        return DASH
    return f"{human_size(bytes_per_second)}/s"


def human_duration(seconds: float | None) -> str:
    if seconds is None or seconds < 0:
        return DASH
    seconds = int(round(seconds))
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours}h {minutes:02d}m"
    if minutes:
        return f"{minutes}m {secs:02d}s"
    return f"{secs}s"


def relative_time(timestamp: float, now: float | None = None) -> str:
    delta = (now if now is not None else time.time()) - timestamp
    if delta < 60:
        return tr("just now")
    if delta < 3600:
        return tr("{count} min ago", count=int(delta // 60))
    if delta < 86400:
        return tr("{count} h ago", count=int(delta // 3600))
    return datetime.fromtimestamp(timestamp).strftime("%d %b %Y %H:%M")
