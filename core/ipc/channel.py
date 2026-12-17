"""Named-pipe request/response channel used by the app and the native host."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import secrets
import sys
import threading
from multiprocessing.connection import Client, Connection, Listener
from multiprocessing import AuthenticationError
from pathlib import Path
from typing import Any, Callable

from core.paths import AppPaths

log = logging.getLogger(__name__)

MAX_MESSAGE_BYTES = 256 * 1024
KEY_FILE_NAME = "ipc.key"

Handler = Callable[[dict[str, Any]], dict[str, Any]]


class IpcUnavailable(Exception):
    """FIDM is not running (or its channel cannot be reached)."""


def pipe_address(paths: AppPaths) -> str:
    """A pipe name unique to this user and data folder."""
    digest = hashlib.sha256(f"{os.environ.get('USERNAME', '')}|{paths.root}".lower().encode()).hexdigest()
    if sys.platform == "win32":
        return rf"\\.\pipe\fidm-{digest[:20]}"
    return str(Path("/tmp") / f"fidm-{digest[:20]}.sock")  # for tests on other systems


def _family() -> str:
    return "AF_PIPE" if sys.platform == "win32" else "AF_UNIX"


def key_file(paths: AppPaths) -> Path:
    return paths.root / KEY_FILE_NAME


def load_or_create_key(paths: AppPaths) -> bytes:
    path = key_file(paths)
    try:
        key = bytes.fromhex(path.read_text(encoding="ascii").strip())
        if len(key) >= 32:
            return key
    except (OSError, ValueError):
        pass
    key = secrets.token_bytes(32)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(key.hex(), encoding="ascii")
    os.replace(tmp, path)
    return key


def _read_key(paths: AppPaths) -> bytes:
    try:
        return bytes.fromhex(key_file(paths).read_text(encoding="ascii").strip())
    except (OSError, ValueError) as exc:
        raise IpcUnavailable("FIDM has not been started yet") from exc


def _encode(message: dict[str, Any]) -> bytes:
    data = json.dumps(message, ensure_ascii=False).encode("utf-8")
    if len(data) > MAX_MESSAGE_BYTES:
        raise ValueError("message too large")
    return data


def _decode(data: bytes) -> dict[str, Any]:
    message = json.loads(data.decode("utf-8"))
    if not isinstance(message, dict):
        raise ValueError("message must be a JSON object")
    return message


def send_request(paths: AppPaths, message: dict[str, Any], timeout: float = 10.0) -> dict[str, Any]:
    """Send one request to the running FIDM and return its reply."""
    key = _read_key(paths)
    try:
        conn = Client(pipe_address(paths), family=_family(), authkey=key)
    except (FileNotFoundError, ConnectionRefusedError, OSError, AuthenticationError, EOFError) as exc:
        raise IpcUnavailable("FIDM is not running") from exc
    with conn:
        try:
            conn.send_bytes(_encode(message))
            if not conn.poll(timeout):
                raise IpcUnavailable("FIDM did not answer in time")
            return _decode(conn.recv_bytes(MAX_MESSAGE_BYTES))
        except (EOFError, OSError, ValueError) as exc:
            raise IpcUnavailable(f"FIDM's reply could not be read: {exc}") from exc


class IpcServer:
    """Accepts authenticated requests and answers them with ``handler``.

    The handler runs on a worker thread; it must be thread-safe and quick.
    """

    def __init__(self, paths: AppPaths, handler: Handler) -> None:
        self._paths = paths
        self._handler = handler
        self._listener: Listener | None = None
        self._thread: threading.Thread | None = None
        self._stopping = threading.Event()
        self._key = b""

    def start(self) -> None:
        self._key = load_or_create_key(self._paths)
        self._listener = Listener(pipe_address(self._paths), family=_family(), authkey=self._key)
        self._thread = threading.Thread(target=self._serve, name="fidm-ipc", daemon=True)
        self._thread.start()
        log.info("Local channel ready for the browser extension")

    def _serve(self) -> None:
        assert self._listener is not None
        while not self._stopping.is_set():
            try:
                conn = self._listener.accept()
            except AuthenticationError:
                log.warning("Rejected a local connection that failed authentication")
                continue
            except (OSError, EOFError):
                if self._stopping.is_set():
                    break
                log.debug("Local channel accept failed", exc_info=True)
                continue
            if self._stopping.is_set():
                conn.close()
                break
            threading.Thread(target=self._handle, args=(conn,), name="fidm-ipc-request", daemon=True).start()

    def _handle(self, conn: Connection) -> None:
        with conn:
            try:
                if not conn.poll(10):
                    return
                message = _decode(conn.recv_bytes(MAX_MESSAGE_BYTES))
            except (OSError, EOFError, ValueError) as exc:
                log.warning("Ignored an unreadable local request: %s", exc)
                return
            try:
                reply = self._handler(message)
            except Exception as exc:
                log.exception("Local request failed")
                reply = {"ok": False, "error": f"Internal error: {exc}"}
            try:
                conn.send_bytes(_encode(reply))
            except (OSError, ValueError):
                log.debug("Could not send a local reply", exc_info=True)

    def close(self) -> None:
        if self._listener is None:
            return
        self._stopping.set()
        try:
            # accept() blocks; a throw-away connection wakes it up.
            Client(pipe_address(self._paths), family=_family(), authkey=self._key).close()
        except Exception:
            pass
        if self._thread is not None:
            self._thread.join(timeout=3)
        try:
            self._listener.close()
        except OSError:
            pass
        self._listener = None
