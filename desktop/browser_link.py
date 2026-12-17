"""Receives the browser extension's requests (via the native host) and
hands them to the GUI thread as Qt signals."""

from __future__ import annotations

import logging
from typing import Any

from PySide6.QtCore import QObject, Signal

from core import __version__
from core.ipc.channel import IpcServer
from core.detection.stream_analyzer import analyze_streams, request_headers
from core.ipc.protocol import DownloadRequest, ProtocolError, parse_analyze, parse_download, request_type
from core.paths import AppPaths

log = logging.getLogger(__name__)


class BrowserLink(QObject):
    downloadRequested = Signal(object)  # DownloadRequest
    activateRequested = Signal()

    def __init__(self, paths: AppPaths, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._server = IpcServer(paths, self.handle)

    def start(self) -> bool:
        try:
            self._server.start()
            return True
        except OSError:
            log.exception("The local channel for the browser extension could not be opened")
            return False

    def close(self) -> None:
        self._server.close()

    def handle(self, message: dict[str, Any]) -> dict[str, Any]:
        """Runs on the channel's worker thread; signals are queued to the GUI."""
        try:
            kind = request_type(message)
        except ProtocolError as exc:
            return {"ok": False, "error": str(exc)}
        if kind == "ping":
            return {"ok": True, "version": __version__}
        if kind == "open":
            self.activateRequested.emit()
            return {"ok": True}
        if kind == "analyze":
            # Blocking network reads are fine here: each request has its own thread.
            try:
                request = parse_analyze(message)
            except ProtocolError as exc:
                return {"ok": False, "error": str(exc)}
            log.info("Quality list requested for %d stream address(es)", len(request.urls))
            try:
                return analyze_streams(request.urls, request_headers(
                    request.page_url, request.cookies, request.user_agent))
            except Exception as exc:  # never leave the browser without an answer
                log.exception("Stream analysis failed")
                return {"ok": False, "error": f"Internal error: {exc}"}
        try:
            request: DownloadRequest = parse_download(message)
        except ProtocolError as exc:
            log.warning("Rejected a download request: %s", exc)
            return {"ok": False, "error": str(exc)}
        log.info("Download request from the browser (%s): %s", request.source, request.url)
        self.downloadRequested.emit(request)
        return {"ok": True}
