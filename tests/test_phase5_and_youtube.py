"""Tests for YouTube support and Phase 5 features (bandwidth limit, scheduler, Edge/Firefox)."""

from __future__ import annotations

import asyncio
import json
import os
import time
from datetime import datetime

import pytest

from core.downloader.rate_limiter import RateLimiter
from core.ipc.protocol import parse_download
from core.models import DownloadStatus
from core.paths import AppPaths
from core.scheduler import QueueSchedule, ScheduleManager
from core.streaming.ytdlp import _build_qualities, format_selector, is_youtube_url
from native_host import host, registration


# -- YouTube ----------------------------------------------------------------


@pytest.mark.parametrize("url, expected", [
    ("https://www.youtube.com/watch?v=dQw4w9WgXcQ", True),
    ("https://m.youtube.com/watch?v=abc123&t=10s", True),
    ("https://music.youtube.com/watch?v=abc123", True),
    ("https://youtu.be/dQw4w9WgXcQ", True),
    ("https://www.youtube.com/shorts/abcdef12345", True),
    ("https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ", True),
    ("https://www.youtube.com/", False),
    ("https://www.youtube.com/results?search_query=test", False),
    ("https://example.com/watch?v=123", False),
])
def test_is_youtube_url(url, expected):
    assert is_youtube_url(url) is expected


def test_build_qualities_picks_best_codecs_and_audio():
    info = {
        "duration": 100,
        "formats": [
            {"format_id": "140", "ext": "m4a", "vcodec": "none", "acodec": "mp4a.40.2", "abr": 128, "filesize": 1_600_000},
            {"format_id": "251", "ext": "webm", "vcodec": "none", "acodec": "opus", "abr": 160, "filesize": 2_000_000},
            {"format_id": "137", "ext": "mp4", "vcodec": "avc1.640028", "acodec": "none", "height": 1080, "width": 1920, "vbr": 4000, "filesize": 50_000_000},
            {"format_id": "248", "ext": "webm", "vcodec": "vp9", "acodec": "none", "height": 1080, "width": 1920, "vbr": 4500, "filesize": 55_000_000},
            {"format_id": "22", "ext": "mp4", "vcodec": "avc1.64001F", "acodec": "mp4a.40.2", "height": 720, "width": 1280, "tbr": 2000, "filesize": 25_000_000},
            {"format_id": "drm", "ext": "mp4", "vcodec": "avc1", "acodec": "none", "height": 2160, "has_drm": True},
        ],
    }
    quals = _build_qualities(info)
    assert [q.id for q in quals] == ["1080p", "720p", "audio"]
    assert quals[0].codecs.startswith("avc1")
    assert quals[0].estimated_size == 51_600_000
    assert quals[1].estimated_size == 25_000_000
    assert quals[2].estimated_size == 1_600_000


def test_format_selector():
    assert "bestaudio" in format_selector("audio", True)
    assert "height<=1080" in format_selector("1080p", True)
    assert "+" in format_selector("1080p", True)
    assert "+" not in format_selector("1080p", False)


def test_protocol_accepts_ytdlp_stream():
    req = parse_download({
        "type": "download",
        "source": "video",
        "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        "stream": "ytdlp",
        "quality": "1080p",
    })
    assert req.stream == "ytdlp"
    assert req.quality == "1080p"


# -- Bandwidth limit --------------------------------------------------------


def test_config_speed_limit_clamped(config):
    assert config.config.speed_limit_kbps == 0
    config.update(speed_limit_kbps=512)
    assert config.config.speed_limit_kbps == 512
    config.update(speed_limit_kbps=-50)
    assert config.config.speed_limit_kbps == 0


def test_rate_limiter_unlimited_and_throttled():
    async def run():
        unlimited = RateLimiter(0)
        t0 = time.monotonic()
        await unlimited.consume(10_000_000)
        assert time.monotonic() - t0 < 0.05

        limited = RateLimiter(100_000)  # 100 KB/s
        await limited.consume(100_000)  # consumes initial 1s burst
        t1 = time.monotonic()
        await limited.consume(15_000)   # should sleep ~0.15s
        elapsed = time.monotonic() - t1
        assert elapsed >= 0.10

    asyncio.run(run())


# -- Scheduler --------------------------------------------------------------


def test_scheduler_starts_and_stops_queue(manager, tmp_path):
    q = manager.create_queue("Night")
    item = manager.add_download("https://example.com/big.iso", queue_id=q.id, start=False)
    assert item.status is DownloadStatus.PAUSED

    sched_file = tmp_path / "schedules.json"
    scheduler = ScheduleManager(sched_file, manager)
    scheduler.save(QueueSchedule(
        queue_id=q.id,
        enabled=True,
        start_time="02:00",
        stop_enabled=True,
        stop_time="06:00",
        weekdays=(0, 1, 2, 3, 4),  # Mon-Fri
    ))

    # Reload from disk
    scheduler2 = ScheduleManager(sched_file, manager)
    loaded = scheduler2.get(q.id)
    assert loaded.enabled is True
    assert loaded.start_time == "02:00"
    assert loaded.stop_time == "06:00"

    # Saturday 02:00 -> should NOT fire
    sat = datetime(2026, 12, 19, 2, 0)
    assert sat.weekday() == 5
    assert scheduler2.tick(sat) == []
    assert manager.get(item.id).status is DownloadStatus.PAUSED

    # Monday 02:00 -> starts queue (paused -> queued)
    mon_start = datetime(2026, 12, 21, 2, 0)
    assert mon_start.weekday() == 0
    assert scheduler2.tick(mon_start) == [(q.id, "start")]
    assert manager.get(item.id).status is DownloadStatus.QUEUED

    # Calling tick again in the same minute does not double-fire
    assert scheduler2.tick(mon_start) == []

    # Monday 06:00 -> pauses queue (queued -> paused)
    mon_stop = datetime(2026, 12, 21, 6, 0)
    assert scheduler2.tick(mon_stop) == [(q.id, "stop")]
    assert manager.get(item.id).status is DownloadStatus.PAUSED


# -- Edge & Firefox ---------------------------------------------------------


def test_edge_and_firefox_registration_and_host(tmp_path):
    assert "edge" in registration.BROWSERS
    assert "firefox" in registration.BROWSERS

    paths = AppPaths(tmp_path)
    ff_manifest = registration.write_manifest(paths, "firefox")
    data = json.loads(ff_manifest.read_text(encoding="utf-8"))
    assert data["allowed_extensions"] == [registration.FIREFOX_EXTENSION_ID]
    assert "allowed_origins" not in data

    assert host.origin_allowed(["fidm-host", registration.ALLOWED_ORIGINS[0]])
    assert host.origin_allowed(["fidm-host", str(ff_manifest), registration.FIREFOX_EXTENSION_ID])
    assert not host.origin_allowed(["fidm-host", str(ff_manifest), "evil@example.com"])


# -- GUI smoke for SchedulerPage & SettingsPage -----------------------------


def test_scheduler_and_speed_limit_gui(manager, config, tmp_path):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    widgets = pytest.importorskip("PySide6.QtWidgets")
    from desktop.bridge import ManagerBridge
    from desktop.ui.main_window import MainWindow

    app = widgets.QApplication.instance() or widgets.QApplication([])  # noqa: F841
    bridge = ManagerBridge(manager)
    window = MainWindow(manager, config, AppPaths(tmp_path), bridge)
    try:
        window.show_view("scheduler")
        sched_page = window.pages["scheduler"]
        sched_page.enabled_check.setChecked(True)
        sched_page.save_button.click()
        assert "02:00" in sched_page.summary_label.text()

        window.show_view("settings")
        settings_page = window.pages["settings"]
        settings_page.speed_limit.setValue(250)
        settings_page.save()
        assert config.config.speed_limit_kbps == 250
    finally:
        window.close()
        bridge.detach()


def test_analyze_youtube_does_not_pass_browser_session(monkeypatch):
    """Signed-in browser cookies made YouTube return no formats ("Requested
    format is not available"), so yt-dlp must get none of the browser's headers."""
    import core.streaming.ytdlp as ytdlp_module

    captured = {}

    class FakeYDL:
        def __init__(self, opts):
            captured.update(opts)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def extract_info(self, url, download=False):
            return {"title": "t", "duration": 1, "formats": [
                {"format_id": "18", "height": 360, "width": 640, "vcodec": "avc1", "acodec": "mp4a", "ext": "mp4"},
            ]}

    class FakeModule:
        YoutubeDL = FakeYDL

    monkeypatch.setattr(ytdlp_module, "_import_ytdlp", lambda: FakeModule)
    result = ytdlp_module.analyze_youtube(
        "https://www.youtube.com/watch?v=abc",
        {"Cookie": "SAPISID=secret", "User-Agent": "Mozilla/5.0", "Referer": "https://www.youtube.com/"},
    )
    assert result["ok"] is True
    assert "http_headers" not in captured
    assert captured.get("ignore_no_formats_error") is True
