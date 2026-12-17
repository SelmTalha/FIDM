"""Browser integration: request validation, the local channel, the native
host, browser registration and the extension manifest."""

from __future__ import annotations

import base64
import hashlib
import io
import json
import struct
import sys
import threading
import time
from pathlib import Path

import pytest

from core.ipc.channel import IpcServer, IpcUnavailable, key_file, send_request
from core.ipc.protocol import ProtocolError, parse_download, request_type
from core.paths import AppPaths
from native_host import registration
from native_host.host import NOT_RUNNING, Host, main as host_main, origin_allowed
from native_host.messaging import MessagingError, read_message, write_message

ROOT = Path(__file__).resolve().parents[1]
EXTENSION = ROOT / "browser" / "chrome"


# -- protocol ---------------------------------------------------------------

def test_parse_download_keeps_known_fields_only():
    req = parse_download({"type": "download", "url": "https://Example.com/a.mp4#t=3",
                          "page_url": "https://example.com/watch", "file_name": "My video.mp4",
                          "mime": "video/mp4", "source": "video", "size": 1234, "evil": "x"})
    assert req.url == "https://example.com/a.mp4"
    assert req.page_url == "https://example.com/watch"
    assert req.source == "video" and req.size == 1234
    assert "evil" not in req.to_message()


@pytest.mark.parametrize("message", [
    {"type": "download"},
    {"type": "download", "url": "file:///C:/Windows/win.ini"},
    {"type": "download", "url": "javascript:alert(1)"},
    {"type": "download", "url": "https://user:pw@example.com/x"},
    {"type": "download", "url": "https://example.com/x", "cookies": "a" * 20000},
    {"type": "download", "url": "https://example.com/x", "cookies": "a=1\r\nX-Evil: 1"},
    {"type": "download", "url": "https://example.com/x", "source": "other"},
    {"type": "download", "url": 42},
])
def test_parse_download_rejects_bad_input(message):
    with pytest.raises(ProtocolError):
        parse_download(message)


def test_non_web_referrer_is_dropped_not_fatal():
    assert parse_download({"type": "download", "url": "https://e.com/f.zip",
                           "page_url": "chrome://newtab/"}).page_url is None


@pytest.mark.parametrize("message", [None, [], "ping", {"type": "shell"}])
def test_unknown_request_types(message):
    with pytest.raises(ProtocolError):
        request_type(message)


# -- local channel -------------------------------------------------------------

@pytest.fixture
def paths(tmp_path):
    return AppPaths(tmp_path / "data").ensure()


@pytest.fixture
def echo_server(paths):
    server = IpcServer(paths, lambda message: {"ok": True, "echo": message})
    server.start()
    yield server
    server.close()


def test_channel_round_trip(paths, echo_server):
    reply = send_request(paths, {"type": "ping", "text": "çğüş"})
    assert reply == {"ok": True, "echo": {"type": "ping", "text": "çğüş"}}


def test_channel_rejects_wrong_key(paths, echo_server):
    key_file(paths).write_text("00" * 32, encoding="ascii")
    with pytest.raises(IpcUnavailable):
        send_request(paths, {"type": "ping"}, timeout=2)


def test_channel_unavailable_without_app(paths):
    with pytest.raises(IpcUnavailable):
        send_request(paths, {"type": "ping"}, timeout=1)


def test_channel_handler_errors_become_replies(paths):
    def broken(message):
        raise RuntimeError("boom")
    server = IpcServer(paths, broken)
    server.start()
    try:
        reply = send_request(paths, {"type": "ping"})
        assert reply["ok"] is False and "boom" in reply["error"]
    finally:
        started = time.monotonic()
        server.close()
        assert time.monotonic() - started < 3


# -- native messaging -----------------------------------------------------------

def test_framing_round_trip():
    stream = io.BytesIO()
    write_message(stream, {"ok": True, "name": "vidéo"})
    stream.seek(0)
    assert read_message(stream) == {"ok": True, "name": "vidéo"}
    assert read_message(stream) is None


def test_framing_rejects_oversized_and_truncated():
    with pytest.raises(MessagingError):
        read_message(io.BytesIO(struct.pack("<I", 2 * 1024 * 1024)))
    with pytest.raises(MessagingError):
        read_message(io.BytesIO(struct.pack("<I", 10) + b"{}"))


def test_only_fidm_extension_may_start_the_host():
    assert origin_allowed(["host", registration.ALLOWED_ORIGINS[0]])
    assert not origin_allowed(["host", "chrome-extension://aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa/"])
    assert not origin_allowed(["host"])


def test_host_main_refuses_unknown_caller(paths, monkeypatch):
    monkeypatch.setenv("FIDM_DATA_DIR", str(paths.root))
    out = io.BytesIO()
    assert host_main(["host", "chrome-extension://evil/"], io.BytesIO(), out) == 1
    assert out.getvalue() == b""


def test_host_forwards_download_to_running_app(paths):
    received = []

    def app(message):
        if message["type"] == "download":
            received.append(message)
        return {"ok": True}

    server = IpcServer(paths, app)
    server.start()
    try:
        launched = []
        host = Host(paths, launcher=lambda: launched.append(1))
        reply = host.handle({"type": "download", "url": "https://example.com/v.mp4",
                             "source": "video", "cookies": "a=1"})
        assert reply == {"ok": True}
        assert not launched
        assert received[0]["url"] == "https://example.com/v.mp4"
        assert received[0]["cookies"] == "a=1"
        assert host.handle({"type": "download", "url": "ftp://x"})["ok"] is False
    finally:
        server.close()


def test_host_starts_app_when_needed(paths):
    servers = []

    def launch():
        server = IpcServer(paths, lambda m: {"ok": True})
        threading.Timer(0.3, server.start).start()
        servers.append(server)

    host = Host(paths, launcher=launch, start_timeout=10)
    try:
        assert host.handle({"type": "download", "url": "https://example.com/f.zip"}) == {"ok": True}
        assert len(servers) == 1
    finally:
        for server in servers:
            server.close()


def test_host_reports_when_app_cannot_start(paths):
    host = Host(paths, launcher=lambda: None, start_timeout=0.5)
    reply = host.handle({"type": "download", "url": "https://example.com/f.zip"})
    assert reply == {"ok": False, "code": "app_not_running", "error": NOT_RUNNING}
    ping = host.handle({"type": "ping"})
    assert ping["ok"] is True and ping["app_running"] is False


def test_host_main_answers_each_message(paths, monkeypatch):
    monkeypatch.setenv("FIDM_DATA_DIR", str(paths.root))
    incoming = io.BytesIO()
    write_message(incoming, {"type": "ping"})
    write_message(incoming, {"type": "nope"})
    incoming.seek(0)
    out = io.BytesIO()
    assert host_main(["host", registration.ALLOWED_ORIGINS[0]], incoming, out) == 0
    out.seek(0)
    first, second = read_message(out), read_message(out)
    assert first["ok"] is True and first["app_running"] is False
    assert second["ok"] is False


# -- registration and extension ---------------------------------------------------

def test_extension_id_matches_manifest_key():
    manifest = json.loads((EXTENSION / "manifest.json").read_text(encoding="utf-8"))
    digest = hashlib.sha256(base64.b64decode(manifest["key"])).hexdigest()[:32]
    assert "".join(chr(ord("a") + int(c, 16)) for c in digest) == registration.EXTENSION_ID


def test_extension_asks_only_for_needed_permissions():
    manifest = json.loads((EXTENSION / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["manifest_version"] == 3
    # webRequest only observes (no blocking): it notes stream playlist addresses.
    assert set(manifest["permissions"]) == {"nativeMessaging", "contextMenus", "downloads",
                                            "storage", "cookies", "webRequest"}
    for name in ("background.js", "content.js", "i18n.js", "popup.html", "popup.js",
                 "icons/icon16.png", "icons/icon128.png"):
        assert (EXTENSION / name).exists(), name
    background = (EXTENSION / "background.js").read_text(encoding="utf-8")
    assert f'"{registration.HOST_NAME}"' in background
    # nothing is sent anywhere but the native host
    for script in ("background.js", "content.js", "i18n.js", "popup.js"):
        text = (EXTENSION / script).read_text(encoding="utf-8")
        assert "fetch(" not in text and "XMLHttpRequest" not in text


@pytest.mark.skipif(sys.platform != "win32", reason="Windows registry")
def test_install_status_uninstall(paths):
    base = "Software\\FIDM-tests\\"
    try:
        manifest = registration.install(paths, registry_base=base)
        data = json.loads(manifest.read_text(encoding="utf-8"))
        assert data["name"] == registration.HOST_NAME
        assert data["allowed_origins"] == list(registration.ALLOWED_ORIGINS)
        assert data["type"] == "stdio" and Path(data["path"]).exists()
        assert all(s.ok for s in registration.status(paths, registry_base=base))
        assert registration.repair_if_stale(paths, registry_base=base) is False

        # pointing at a missing program is repaired, unregistered browsers stay untouched
        registration.uninstall(paths, browsers=("brave",), registry_base=base)
        Path(data["path"]).unlink()
        assert registration.repair_if_stale(paths, registry_base=base) is True
        states = {s.browser: s for s in registration.status(paths, registry_base=base)}
        assert states["chrome"].ok and not states["brave"].registered
    finally:
        registration.uninstall(paths, registry_base=base)
    assert not any(s.registered for s in registration.status(paths, registry_base=base))
    _delete_tree("Software\\FIDM-tests")


def _delete_tree(path):
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
            children = []
            index = 0
            while True:
                try:
                    children.append(winreg.EnumKey(key, index))
                    index += 1
                except OSError:
                    break
        for child in children:
            _delete_tree(path + "\\" + child)
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, path)
    except FileNotFoundError:
        pass


def test_extension_languages_have_the_same_texts():
    import re
    source = (EXTENSION / "i18n.js").read_text(encoding="utf-8")
    blocks = dict(re.findall(r"\n  (en|tr): \{(.*?)\n  \},", source, re.DOTALL))
    keys = {lang: set(re.findall(r"^\s+(\w+):", body, re.MULTILINE)) for lang, body in blocks.items()}
    assert keys["en"] and keys["en"] == keys["tr"]
    manifest = json.loads((EXTENSION / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["content_scripts"][0]["js"] == ["i18n.js", "content.js"]
    used = set()
    for script in ("background.js", "content.js", "popup.js", "popup.html"):
        text = (EXTENSION / script).read_text(encoding="utf-8")
        used |= set(re.findall(r'(?:fidmText\(language, |\bt\(|data-i18n=|showStatus\("\w*", )"(\w+)"', text))
    assert used and used <= keys["en"], used - keys["en"]


def test_stream_requests_are_validated():
    from core.ipc.protocol import parse_analyze

    request = parse_download({"type": "download", "url": "https://cdn.example.com/a/master.m3u8",
                              "stream": "hls", "quality": "1080p"})
    assert (request.stream, request.quality) == ("hls", "1080p")
    assert request.to_message()["quality"] == "1080p"
    for bad in ({"stream": "rtmp"}, {"quality": "1080p"}, {"stream": "hls", "quality": "1080p; rm"}):
        with pytest.raises(ProtocolError):
            parse_download({"type": "download", "url": "https://x.example.com/a.m3u8", **bad})
    analyze = parse_analyze({"type": "analyze", "urls": ["https://a.example.com/1.m3u8",
                                                         "https://a.example.com/1.m3u8",
                                                         "https://a.example.com/2.mpd"],
                             "page_url": "https://a.example.com/watch", "cookies": "s=1"})
    assert analyze.urls == ("https://a.example.com/1.m3u8", "https://a.example.com/2.mpd")
    assert analyze.to_message()["cookies"] == "s=1"
    for bad in ({"urls": []}, {"urls": "https://a/1.m3u8"}, {"urls": ["file:///c:/x.m3u8"]}):
        with pytest.raises(ProtocolError):
            parse_analyze({"type": "analyze", **bad})


def test_firefox_extension_matches_chrome():
    """browser/firefox is browser/chrome plus its own manifest (packaging/sync_extensions.py)."""
    import json
    from pathlib import Path
    import core
    root = Path(__file__).resolve().parents[1] / "browser"
    for name in ("background.js", "content.js", "i18n.js", "popup.html", "popup.js"):
        assert (root / "chrome" / name).read_bytes() == (root / "firefox" / name).read_bytes(), name
    chrome = json.loads((root / "chrome" / "manifest.json").read_text(encoding="utf-8"))
    firefox = json.loads((root / "firefox" / "manifest.json").read_text(encoding="utf-8"))
    assert chrome["version"] == firefox["version"] == core.__version__
    assert chrome["permissions"] == firefox["permissions"]
    assert firefox["browser_specific_settings"]["gecko"]["id"] == "fidm@fidm.app"
    assert firefox["background"] == {"scripts": ["i18n.js", "background.js"]}
