"""Automatic file naming and duplicate-name handling."""

from __future__ import annotations

import mimetypes
import re
from pathlib import Path, PurePosixPath
from typing import Iterable
from urllib.parse import unquote, urlsplit

from core.security.download_validator import sanitize_filename


def filename_from_url(url: str) -> str:
    """Derive a safe file name from the last path segment of ``url``."""
    parts = urlsplit(url)
    segment = PurePosixPath(unquote(parts.path)).name
    if segment:
        return sanitize_filename(segment)
    host = (parts.hostname or "download").replace(".", "_")
    return sanitize_filename(host)


_CD_EXT = re.compile(r"filename\*\s*=\s*([^']*)'[^']*'([^;]+)", re.IGNORECASE)
_CD_QUOTED = re.compile(r'filename\s*=\s*"((?:[^"\\]|\\.)*)"', re.IGNORECASE)
_CD_PLAIN = re.compile(r"filename\s*=\s*([^;\s]+)", re.IGNORECASE)


def filename_from_content_disposition(value: str | None) -> str | None:
    """Extract and sanitise the file name of a Content-Disposition header.

    Prefers the RFC 6266 / 5987 ``filename*=charset''...`` form.
    Returns None when the header carries no usable name.
    """
    if not value:
        return None
    name = None
    match = _CD_EXT.search(value)
    if match:
        charset = match.group(1).strip() or "utf-8"
        try:
            name = unquote(match.group(2).strip(), encoding=charset, errors="strict")
        except (LookupError, UnicodeDecodeError):
            name = None
    if name is None:
        match = _CD_QUOTED.search(value)
        if match:
            name = re.sub(r"\\(.)", r"\1", match.group(1))
    if name is None:
        match = _CD_PLAIN.search(value)
        if match:
            name = match.group(1).strip("'\"")
    if not name:
        return None
    # Some servers send a full path; keep only the last component.
    name = re.split(r"[\\/]", name)[-1]
    cleaned = sanitize_filename(name, fallback="")
    return cleaned or None


def ensure_extension(file_name: str, mime_type: str | None) -> str:
    """Append the extension for ``mime_type`` if the name has none."""
    if PurePosixPath(file_name).suffix or not mime_type:
        return file_name
    ext = mimetypes.guess_extension(mime_type.split(";", 1)[0].strip().lower())
    return f"{file_name}{ext}" if ext else file_name


def unique_filename(directory: Path, file_name: str, taken: Iterable[str] = ()) -> str:
    """Return ``file_name`` or 'name (n).ext' so it clashes with nothing.

    A name is taken if a file of that name exists in ``directory`` or if it
    is in ``taken`` (names reserved by other downloads that have not created
    their file yet). Comparison is case-insensitive, as on Windows.
    """
    reserved = {name.casefold() for name in taken}

    def free(candidate: str) -> bool:
        return candidate.casefold() not in reserved and not (directory / candidate).exists()

    if free(file_name):
        return file_name
    path = PurePosixPath(file_name)
    stem, suffix = path.stem, path.suffix
    counter = 1
    while True:
        candidate = sanitize_filename(f"{stem} ({counter}){suffix}")
        if free(candidate):
            return candidate
        counter += 1


_STREAM_SUFFIXES = (".m3u8", ".m3u", ".mpd", ".mp4", ".m4v", ".m4a", ".ts", ".webm", ".mkv", ".mov")


def stream_file_name(name: str, quality: str | None) -> str:
    """A stream is saved as one MP4 (M4A for audio only), whatever the
    manifest was called."""
    stem = name
    if stem.lower().endswith(_STREAM_SUFFIXES):
        stem = stem.rsplit(".", 1)[0]
    stem = stem.strip() or "video"
    return stem + (".m4a" if quality == "audio" else ".mp4")
