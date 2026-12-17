"""Chrome / Brave native messaging framing: a 4-byte little-endian length,
then that many bytes of UTF-8 JSON, on stdin and stdout."""

from __future__ import annotations

import json
import struct
from typing import Any, BinaryIO

MAX_INCOMING = 1024 * 1024  # Chrome's own limit for messages to a host


class MessagingError(Exception):
    pass


def read_message(stream: BinaryIO) -> Any | None:
    """Return the next message, or None at end of input."""
    header = stream.read(4)
    if not header:
        return None
    if len(header) != 4:
        raise MessagingError("truncated length header")
    (length,) = struct.unpack("<I", header)
    if length > MAX_INCOMING:
        raise MessagingError(f"message too large ({length} bytes)")
    data = stream.read(length)
    if len(data) != length:
        raise MessagingError("truncated message")
    try:
        return json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise MessagingError(f"invalid JSON: {exc}") from exc


def write_message(stream: BinaryIO, message: Any) -> None:
    data = json.dumps(message, ensure_ascii=False).encode("utf-8")
    stream.write(struct.pack("<I", len(data)) + data)
    stream.flush()
