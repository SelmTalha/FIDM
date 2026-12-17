"""FIDM's native messaging host.

Chrome or Brave starts this program when FIDM's extension sends a message.
It checks that the caller is FIDM's own extension, validates the request,
starts FIDM if it is not running and forwards the request over the local
channel. It never downloads anything itself and never opens a network port.
"""

from __future__ import annotations

import logging
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import __version__  # noqa: E402
from core.ipc.channel import IpcUnavailable, send_request  # noqa: E402
from core.ipc.protocol import ProtocolError, parse_analyze, parse_download, request_type  # noqa: E402
from core.logging_setup import configure_logging  # noqa: E402
from core.paths import AppPaths  # noqa: E402
from native_host.messaging import MessagingError, read_message, write_message  # noqa: E402
from native_host.registration import ALLOWED_EXTENSIONS, ALLOWED_ORIGINS, install_dir, is_frozen  # noqa: E402

log = logging.getLogger("fidm.host")

APP_START_TIMEOUT = 25.0
ANALYZE_TIMEOUT = 45.0  # FIDM reads the stream's playlists before answering
NOT_RUNNING = "FIDM could not be started. Open FIDM once, then try again."


def app_command() -> tuple[list[str], Path]:
    """How to start the FIDM window, and in which folder."""
    folder = install_dir()
    if is_frozen():
        return [str(folder / "FIDM.exe")], folder
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    python = pythonw if pythonw.exists() else Path(sys.executable)
    return [str(python), "-m", "desktop.main"], folder


def launch_app() -> None:
    command, folder = app_command()
    flags = 0
    if sys.platform == "win32":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    log.info("Starting FIDM: %s", command)
    try:
        # Break away from the browser's job object so FIDM keeps running
        # after this host exits; fall back if the job does not allow it.
        subprocess.Popen(command, cwd=folder, close_fds=True,
                         creationflags=flags | getattr(subprocess, "CREATE_BREAKAWAY_FROM_JOB", 0))
    except OSError:
        subprocess.Popen(command, cwd=folder, close_fds=True, creationflags=flags)


def allow_foreground() -> None:
    """Let FIDM bring its dialog to the front (the browser is in front now)."""
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.user32.AllowSetForegroundWindow(-1)  # ASFW_ANY
        except Exception:
            pass


class Host:
    def __init__(self, paths: AppPaths, launcher: Callable[[], None] = launch_app,
                 start_timeout: float = APP_START_TIMEOUT) -> None:
        self._paths = paths
        self._launch = launcher
        self._start_timeout = start_timeout

    def _app_version(self) -> str | None:
        """The running FIDM's version, or None if it is not running."""
        try:
            reply = send_request(self._paths, {"type": "ping"}, timeout=3)
        except IpcUnavailable:
            return None
        return str(reply.get("version") or "?") if reply.get("ok") else None

    def _app_running(self) -> bool:
        return self._app_version() is not None

    def _ensure_app(self) -> None:
        if self._app_running():
            return
        self._launch()
        deadline = time.monotonic() + self._start_timeout
        while time.monotonic() < deadline:
            time.sleep(0.25)
            if self._app_running():
                return
        raise IpcUnavailable(NOT_RUNNING)

    def handle(self, message: Any) -> dict[str, Any]:
        try:
            kind = request_type(message)
            if kind == "ping":
                app_version = self._app_version()
                return {"ok": True, "version": __version__, "app_running": app_version is not None,
                        "app_version": app_version}
            if kind == "open":
                self._ensure_app()
                allow_foreground()
                return send_request(self._paths, {"type": "open"})
            if kind == "analyze":
                analyze = parse_analyze(message)
                self._ensure_app()
                return send_request(self._paths, analyze.to_message(), timeout=ANALYZE_TIMEOUT)
            request = parse_download(message)
            self._ensure_app()
            allow_foreground()
            return send_request(self._paths, request.to_message())
        except ProtocolError as exc:
            log.warning("Rejected a request from the extension: %s", exc)
            return {"ok": False, "error": str(exc)}
        except IpcUnavailable as exc:
            log.warning("FIDM unavailable: %s", exc)
            return {"ok": False, "code": "app_not_running", "error": NOT_RUNNING}


def origin_allowed(argv: list[str]) -> bool:
    # Chrome/Brave/Edge pass the caller's origin as argv[1];
    # Firefox passes the manifest path as argv[1] and the extension ID as argv[2].
    if len(argv) > 1 and argv[1] in ALLOWED_ORIGINS:
        return True
    if len(argv) > 2 and argv[2] in ALLOWED_EXTENSIONS:
        return True
    return False


def main(argv: list[str] | None = None, stdin=None, stdout=None) -> int:
    argv = sys.argv if argv is None else argv
    stdin = stdin or sys.stdin.buffer
    stdout = stdout or sys.stdout.buffer
    paths = AppPaths.from_environment().ensure()
    configure_logging(paths.log_dir, "INFO", file_name="native-host.log", console=False)
    if not origin_allowed(argv):
        log.warning("Refused to start for caller %r", argv[1:2])
        return 1
    host = Host(paths)
    while True:
        try:
            message = read_message(stdin)
        except MessagingError as exc:
            log.warning("Unreadable message from the browser: %s", exc)
            return 1
        if message is None:
            return 0
        write_message(stdout, host.handle(message))


if __name__ == "__main__":
    sys.exit(main())
