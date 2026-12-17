"""End-to-end tests of the download engine against a local HTTP server."""

from __future__ import annotations

import os
import time
from pathlib import Path

import pytest

from core.downloader import resume_manager
from core.downloader.download_manager import DownloadManager
from core.downloader.http_engine import HttpEngine
from core.models import Category, DownloadStatus
from tests.http_test_server import Resource, LocalServer

S = DownloadStatus


def wait_for(condition, timeout=15.0, message="condition"):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return
        time.sleep(0.02)
    raise AssertionError(f"Timed out waiting for {message}")


@pytest.fixture
def server():
    s = LocalServer()
    yield s
    s.close()


@pytest.fixture
def live(db, config):
    config.update(connections_per_download=4, max_concurrent_downloads=3)
    engine = HttpEngine(config, min_segment_size=64 * 1024, retry_base_delay=0.05,
                        progress_interval=0.05, state_save_interval=0.05)
    manager = DownloadManager(db, config, engine)
    yield manager
    engine.close()


def finished(manager, download_id):
    return lambda: manager.get(download_id).status in (S.COMPLETED, S.FAILED)


def payload(size: int) -> bytes:
    return os.urandom(size)


def test_multi_connection_download(live, server):
    data = payload(3 * 1024 * 1024)
    url = server.add("/big.bin", Resource(data, delay=0.001))
    item = live.add_download(url)
    wait_for(finished(live, item.id))
    item = live.get(item.id)
    assert item.status is S.COMPLETED, item.error
    assert item.target_path.read_bytes() == data
    assert item.downloaded == item.total_size == len(data)
    starts = {r.split("=")[1].split("-")[0] for r in server.ranges_requested("/big.bin")}
    assert len(starts) > 2, "expected several parallel byte ranges"
    assert not resume_manager.part_path(item.target_path).exists()
    assert not resume_manager.state_path(item.target_path).exists()


def test_server_without_range_support(live, server):
    data = payload(400 * 1024)
    url = server.add("/plain.bin", Resource(data, ranges=False))
    item = live.add_download(url)
    wait_for(finished(live, item.id))
    item = live.get(item.id)
    assert item.status is S.COMPLETED, item.error
    assert item.target_path.read_bytes() == data
    # only the probe asks for a range; the download itself is one plain GET
    assert server.ranges_requested("/plain.bin") == ["bytes=0-0"]


def test_unknown_size(live, server):
    data = payload(200 * 1024)
    url = server.add("/stream.bin", Resource(data, ranges=False, unknown_length=True))
    item = live.add_download(url)
    wait_for(finished(live, item.id))
    item = live.get(item.id)
    assert item.status is S.COMPLETED, item.error
    assert item.target_path.read_bytes() == data
    assert item.total_size == len(data)


def test_empty_file(live, server):
    url = server.add("/empty.txt", Resource(b""))
    item = live.add_download(url)
    wait_for(finished(live, item.id))
    item = live.get(item.id)
    assert item.status is S.COMPLETED, item.error
    assert item.target_path.read_bytes() == b""


def _start_slow(live, server, path, size=2 * 1024 * 1024):
    data = payload(size)
    url = server.add(path, Resource(data, delay=0.01))
    item = live.add_download(url)
    wait_for(lambda: live.get(item.id).downloaded > 100 * 1024, message="some progress")
    live.pause([item.id])
    return data, live.get(item.id)


def test_pause_and_resume(live, server):
    data, item = _start_slow(live, server, "/slow.bin")
    assert item.status is S.PAUSED
    assert resume_manager.part_path(item.target_path).exists()
    state = resume_manager.load_state(item.target_path)
    assert state is not None and 0 < state.downloaded < len(data)

    server.resources["/slow.bin"].delay = 0
    server.requests.clear()
    live.resume([item.id])
    wait_for(finished(live, item.id))
    item = live.get(item.id)
    assert item.status is S.COMPLETED, item.error
    assert item.target_path.read_bytes() == data
    resumed_from = [int(r.split("=")[1].split("-")[0]) for r in server.ranges_requested("/slow.bin")
                    if r != "bytes=0-0"]
    assert resumed_from and min(resumed_from) > 0, "resume must not download from byte 0 again"


def test_changed_file_restarts(live, server):
    _, item = _start_slow(live, server, "/changing.bin")
    new_data = payload(1024 * 1024)
    server.resources["/changing.bin"] = Resource(new_data, etag='"v2"')
    live.resume([item.id])
    wait_for(finished(live, item.id))
    item = live.get(item.id)
    assert item.status is S.COMPLETED, item.error
    assert item.target_path.read_bytes() == new_data


def test_not_found_fails_without_retry(live, server):
    url = server.add("/missing.zip", Resource(b"", status=404))
    item = live.add_download(url)
    wait_for(finished(live, item.id))
    item = live.get(item.id)
    assert item.status is S.FAILED
    assert "404" in item.error
    assert len(server.requests) == 1


def test_transient_errors_are_retried(live, server):
    data = payload(100 * 1024)
    url = server.add("/flaky.bin", Resource(data, fail_times=2))
    item = live.add_download(url)
    wait_for(finished(live, item.id))
    item = live.get(item.id)
    assert item.status is S.COMPLETED, item.error
    assert item.target_path.read_bytes() == data


def test_gives_up_after_max_retries(db, config, server):
    engine = HttpEngine(config, retry_base_delay=0.01, max_retries=2)
    manager = DownloadManager(db, config, engine)
    try:
        url = server.add("/down.bin", Resource(b"x", fail_times=100))
        item = manager.add_download(url)
        wait_for(finished(manager, item.id))
        item = manager.get(item.id)
        assert item.status is S.FAILED
        assert "busy" in item.error and "2 retries" in item.error
    finally:
        engine.close()


def test_respects_server_connection_limit(live, server):
    data = payload(2 * 1024 * 1024)
    url = server.add("/limited.bin", Resource(data, max_parallel=2, delay=0.002))
    item = live.add_download(url)
    wait_for(finished(live, item.id))
    item = live.get(item.id)
    assert item.status is S.COMPLETED, item.error
    assert item.target_path.read_bytes() == data


def test_server_file_name_is_used(live, server):
    url = server.add("/download?id=7", Resource(
        b"%PDF-1.4 test", content_type="application/pdf",
        content_disposition="attachment; filename*=UTF-8''Rapor%20%C3%96zet.pdf"))
    item = live.add_download(url)
    wait_for(finished(live, item.id))
    item = live.get(item.id)
    assert item.status is S.COMPLETED, item.error
    assert item.file_name == "Rapor Özet.pdf"
    assert item.category is Category.DOCUMENT
    assert Path(item.save_dir).name == "Documents"
    assert item.target_path.read_bytes() == b"%PDF-1.4 test"


def test_user_chosen_name_is_kept(live, server):
    url = server.add("/dl", Resource(b"abc", content_disposition='attachment; filename="server.txt"'))
    item = live.add_download(url, file_name="mine.txt")
    wait_for(finished(live, item.id))
    assert live.get(item.id).file_name == "mine.txt"


def test_existing_file_is_never_overwritten(live, server):
    url = server.add("/data.bin", Resource(b"new content"))
    item = live.add_download(url, start=False)
    item.target_path.parent.mkdir(parents=True, exist_ok=True)
    item.target_path.write_bytes(b"precious")
    live.resume([item.id])
    wait_for(finished(live, item.id))
    done = live.get(item.id)
    assert done.status is S.COMPLETED, done.error
    assert item.target_path.read_bytes() == b"precious"
    assert done.file_name == "data (1).bin"
    assert done.target_path.read_bytes() == b"new content"


def test_remove_deletes_partial_files(live, server):
    _, item = _start_slow(live, server, "/removed.bin")
    part = resume_manager.part_path(item.target_path)
    assert part.exists()
    live.remove([item.id])
    assert not part.exists()
    assert not resume_manager.state_path(item.target_path).exists()


def test_live_stats_and_history(live, server):
    data = payload(1024 * 1024)
    url = server.add("/stats.bin", Resource(data, delay=0.01))
    item = live.add_download(url)
    seen = []

    def has_speed():
        stats = live.transfer_stats(item.id)
        if stats and stats.speed > 0:
            seen.append(stats)
            return True
        return False

    wait_for(has_speed, message="live speed")
    assert seen[0].connections >= 1
    wait_for(finished(live, item.id))
    assert live.transfer_stats(item.id) is None
    stats = live.stats()
    assert stats.completed == 1 and stats.total_downloaded == len(data)
    assert stats.average_speed and stats.average_speed > 0


def test_browser_cookies_and_agent_are_sent(live, server):
    data = payload(300 * 1024)
    url = server.add("/private.bin", Resource(data))
    item = live.add_download(url, page_url="https://example.com/page", cookies="session=abc; x=1",
                             user_agent="BrowserUA/1.0")
    wait_for(finished(live, item.id))
    assert live.get(item.id).status is S.COMPLETED
    sent = [h for p, h in server.request_headers if p == "/private.bin"]
    assert sent and all(h.get("Cookie") == "session=abc; x=1" for h in sent)
    assert all(h.get("User-Agent") == "BrowserUA/1.0" for h in sent)
    assert all(h.get("Referer") == "https://example.com/page" for h in sent)
    # never stored: the database copy has no cookies, and removing forgets them
    assert "abc" not in str(live.get(item.id))
    live.remove([item.id])
    assert live.session_headers(item.id) == {}
