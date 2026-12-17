"""File-name and path safety checks for files FIDM writes.

Names come from URLs, servers and users; none of them is trusted. A
sanitised name is always a single path component that is valid on Windows,
and a target path is always checked to stay inside its download folder.
"""

from __future__ import annotations

import re
from pathlib import Path, PurePosixPath

MAX_FILE_NAME_LENGTH = 200

_INVALID_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]')
_RESERVED_NAMES = frozenset(
    ["CON", "PRN", "AUX", "NUL"]
    + [f"COM{i}" for i in range(1, 10)]
    + [f"LPT{i}" for i in range(1, 10)]
)


class PathSecurityError(ValueError):
    """A path would escape its folder or is otherwise unsafe to write."""


def sanitize_filename(name: str, fallback: str = "download") -> str:
    """Turn arbitrary text into a safe Windows file name (one path component)."""
    cleaned = _INVALID_CHARS.sub("_", name or "")
    # Leading dots would allow "." / ".." and hidden names; trailing dots and
    # spaces are silently stripped by Windows, which breaks existence checks.
    cleaned = cleaned.strip().lstrip(".").rstrip(". ")
    cleaned = re.sub(r"\s+", " ", cleaned)
    if not cleaned or set(cleaned) <= {"_"}:
        cleaned = fallback

    stem = cleaned.split(".", 1)[0]
    if stem.upper() in _RESERVED_NAMES:
        cleaned = f"_{cleaned}"

    if len(cleaned) > MAX_FILE_NAME_LENGTH:
        suffix = PurePosixPath(cleaned).suffix
        if len(suffix) > 16:  # not a real extension
            suffix = ""
        cleaned = cleaned[: MAX_FILE_NAME_LENGTH - len(suffix)].rstrip(". ") + suffix
    return cleaned


def validate_save_dir(directory: str | Path) -> Path:
    """Check a download folder chosen by the user or taken from settings."""
    path = Path(directory).expanduser()
    if not str(directory).strip():
        raise PathSecurityError("No download folder is set.")
    if not path.is_absolute():
        raise PathSecurityError(f"The download folder must be an absolute path: {directory}")
    if path.exists() and not path.is_dir():
        raise PathSecurityError(f"The download folder is a file, not a folder: {path}")
    return path.resolve()


def safe_target_path(directory: str | Path, file_name: str) -> Path:
    """Join folder and name, refusing any result outside the folder."""
    base = validate_save_dir(directory)
    if sanitize_filename(file_name) != file_name:
        raise PathSecurityError(f"Unsafe file name: {file_name!r}")
    target = (base / file_name).resolve()
    if target.parent != base:
        raise PathSecurityError(f"{file_name!r} would be written outside {base}")
    return target
