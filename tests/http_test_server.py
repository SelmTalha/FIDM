"""A small local HTTP server whose behaviour each test controls."""

from __future__ import annotations

import re
import threading
import time
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


@dataclass
class Resource:
    data: bytes
    ranges: bool = True
    etag: str | None = '"v1"'
    last_modified: str | None = None
    content_disposition: str | None = None
    content_type: str = "application/octet-stream"
    unknown_length: bool = False  # no Content-Length; body ends when the connection closes
    fail_times: int = 0  # answer 503 this many times first
    status: int | None = None  # always answer with this error status
    delay: float = 0.0  # seconds to sleep per 16 KiB piece
    max_parallel: int | None = None  # 503 beyond this many simultaneous requests


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):  # keep test output quiet
        pass

    def do_GET(self):
        server: LocalServer = self.server.owner
        res = server.resources.get(self.path)
        server.requests.append((self.path, self.headers.get("Range")))
        server.request_headers.append((self.path, dict(self.headers)))
        if res is None:
            return self._error(404)
        if res.status:
            return self._error(res.status)
        with server.lock:
            if res.fail_times > 0:
                res.fail_times -= 1
                return self._error(503, {"Retry-After": "0"})
            server.active += 1
            too_many = res.max_parallel is not None and server.active > res.max_parallel
        try:
            if too_many:
                return self._error(503)
            self._serve(res)
        finally:
            with server.lock:
                server.active -= 1

    def _error(self, code, headers=None):
        self.send_response(code)
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _serve(self, res: Resource):
        data = res.data
        size = len(data)
        start, end, status = 0, size - 1, 200
        range_header = self.headers.get("Range")
        if_range = self.headers.get("If-Range")
        if res.ranges and range_header and not (if_range and if_range != res.etag):
            match = re.match(r"bytes=(\d+)-(\d*)", range_header)
            start = int(match.group(1))
            end = min(int(match.group(2)) if match.group(2) else size - 1, size - 1)
            if start >= size:
                return self._error(416, {"Content-Range": f"bytes */{size}"})
            status = 206
        body = data[start:end + 1] if size else b""
        self.send_response(status)
        self.send_header("Content-Type", res.content_type)
        if res.ranges:
            self.send_header("Accept-Ranges", "bytes")
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        if res.etag:
            self.send_header("ETag", res.etag)
        if res.last_modified:
            self.send_header("Last-Modified", res.last_modified)
        if res.content_disposition:
            self.send_header("Content-Disposition", res.content_disposition)
        if res.unknown_length:
            self.send_header("Connection", "close")
            self.close_connection = True
        else:
            self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            for offset in range(0, len(body), 16384):
                self.wfile.write(body[offset:offset + 16384])
                if res.delay:
                    time.sleep(res.delay)
        except (ConnectionError, OSError):
            pass  # client went away (pause, split segment)


class LocalServer:
    def __init__(self) -> None:
        self.resources: dict[str, Resource] = {}
        self.requests: list[tuple[str, str | None]] = []
        self.request_headers: list[tuple[str, dict[str, str]]] = []
        self.lock = threading.Lock()
        self.active = 0
        self._httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self._httpd.daemon_threads = True
        self._httpd.owner = self
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()

    def add(self, path: str, resource: Resource) -> str:
        self.resources[path] = resource
        return self.url(path)

    def url(self, path: str) -> str:
        host, port = self._httpd.server_address[:2]
        return f"http://{host}:{port}{path}"

    def ranges_requested(self, path: str) -> list[str]:
        return [r for p, r in self.requests if p == path and r]

    def close(self) -> None:
        self._httpd.shutdown()
        self._httpd.server_close()
