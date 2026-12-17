"""Partial-download files and the state needed to resume them.

While a download runs, data goes to ``<name>.fidm-part`` and its progress
to ``<name>.fidm-part.json``: one entry per byte range (segment) plus the
server validators (size, ETag, Last-Modified). A download is resumed only
when the server still reports the same size and validators; otherwise it
starts again from zero, so a changed file is never stitched together from
two versions.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path

log = logging.getLogger(__name__)

PART_SUFFIX = ".fidm-part"
STATE_SUFFIX = ".fidm-part.json"
STATE_VERSION = 1


@dataclass
class Segment:
    start: int
    end: int  # inclusive; -1 when the total size is unknown
    downloaded: int = 0

    @property
    def position(self) -> int:
        return self.start + self.downloaded

    @property
    def remaining(self) -> int:
        if self.end < 0:
            return -1
        return max(self.end - self.position + 1, 0)

    @property
    def done(self) -> bool:
        return self.end >= 0 and self.position > self.end


@dataclass
class ResumeState:
    url: str
    total_size: int | None
    accept_ranges: bool
    etag: str | None = None
    last_modified: str | None = None
    segments: list[Segment] = field(default_factory=list)

    @property
    def downloaded(self) -> int:
        return sum(s.downloaded for s in self.segments)

    def to_json(self) -> str:
        data = asdict(self)
        data["version"] = STATE_VERSION
        return json.dumps(data)

    @classmethod
    def from_json(cls, text: str) -> "ResumeState":
        data = json.loads(text)
        if data.get("version") != STATE_VERSION:
            raise ValueError("unsupported state version")
        segments = [Segment(int(s["start"]), int(s["end"]), int(s["downloaded"]))
                    for s in data["segments"]]
        for s in segments:
            if s.start < 0 or s.downloaded < 0 or (s.end >= 0 and s.position > s.end + 1):
                raise ValueError("inconsistent segment")
        total = data["total_size"]
        return cls(
            url=str(data["url"]),
            total_size=int(total) if total is not None else None,
            accept_ranges=bool(data["accept_ranges"]),
            etag=data.get("etag"),
            last_modified=data.get("last_modified"),
            segments=segments,
        )


def part_path(target: Path) -> Path:
    return target.with_name(target.name + PART_SUFFIX)


def state_path(target: Path) -> Path:
    return target.with_name(target.name + STATE_SUFFIX)


def load_state(target: Path) -> ResumeState | None:
    """The saved state, or None if absent, unreadable, or its part file is gone."""
    path = state_path(target)
    if not path.exists():
        return None
    try:
        state = ResumeState.from_json(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        log.warning("Ignoring unreadable resume state %s: %s", path, exc)
        return None
    part = part_path(target)
    if not part.exists():
        return None
    if state.total_size is not None and part.stat().st_size > state.total_size:
        log.warning("Part file %s is larger than the download; ignoring it", part)
        return None
    return state


def save_state(target: Path, state: ResumeState) -> None:
    path = state_path(target)
    fd, tmp = tempfile.mkstemp(prefix=".fidm-", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(state.to_json())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def discard(target: Path) -> None:
    """Delete FIDM's own temporary files for ``target`` (never the target itself)."""
    for path in (part_path(target), state_path(target)):
        try:
            path.unlink()
        except FileNotFoundError:
            pass
        except OSError:
            log.exception("Could not delete %s", path)


def is_compatible(state: ResumeState, total_size: int | None, accept_ranges: bool,
                  etag: str | None, last_modified: str | None) -> bool:
    """May the saved bytes be kept, given what the server reports now?"""
    if not (state.accept_ranges and accept_ranges):
        return False
    if state.total_size is None or state.total_size != total_size:
        return False
    if state.etag and etag and state.etag != etag:
        return False
    if state.last_modified and last_modified and state.last_modified != last_modified:
        return False
    if not (state.etag or state.last_modified):
        # Without validators a same-size change cannot be detected; accept, as
        # browsers and other download managers do, but log it.
        log.info("Resuming %s without ETag/Last-Modified validation", state.url)
    return True
