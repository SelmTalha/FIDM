from __future__ import annotations

from pathlib import Path

import pytest

from core.downloader.download_manager import DownloadManager, ManagerEvent
from core.models import Category, DownloadStatus, Priority
from core.security.download_validator import PathSecurityError
from core.security.url_validator import UrlValidationError
from core.storage.history import HistoryEvent

S = DownloadStatus


def test_add_uses_category_folder_and_unique_names(manager, config, tmp_path):
    first = manager.add_download("https://example.com/v/clip.mp4")
    second = manager.add_download("https://example.org/other/clip.mp4")
    base = Path(config.config.download_dir)
    assert first.category is Category.VIDEO
    assert Path(first.save_dir) == (base / "Video").resolve()
    assert first.file_name == "clip.mp4"
    assert second.file_name == "clip (1).mp4"
    assert first.status is S.QUEUED


def test_add_respects_existing_file_on_disk(manager, tmp_path):
    folder = tmp_path / "custom"
    folder.mkdir()
    (folder / "data.bin").write_bytes(b"x")
    item = manager.add_download("https://example.com/data.bin", save_dir=str(folder))
    assert item.file_name == "data (1).bin"


def test_add_without_category_folders(manager, config):
    config.update(use_category_folders=False)
    item = manager.add_download("https://example.com/a.zip")
    assert Path(item.save_dir) == Path(config.config.download_dir).resolve()


def test_add_rejects_bad_input(manager):
    with pytest.raises(UrlValidationError):
        manager.add_download("ftp://example.com/a.zip")
    with pytest.raises(PathSecurityError):
        manager.add_download("https://example.com/a.zip", save_dir="relative")
    assert manager.items() == []


def test_custom_name_is_sanitised(manager):
    item = manager.add_download("https://example.com/x", file_name="..\\..\\evil.exe")
    assert "\\" not in item.file_name and "/" not in item.file_name
    assert item.category is Category.PROGRAM


def test_download_later_is_paused(manager):
    item = manager.add_download("https://example.com/a.zip", start=False)
    assert item.status is S.PAUSED


def test_listeners_and_history(manager):
    events = []
    manager.add_listener(lambda event, item: events.append((event, item.id if item else None)))
    item = manager.add_download("https://example.com/a.zip")
    manager.pause([item.id])
    manager.resume([item.id])
    manager.remove([item.id])
    assert [e for e, _ in events] == [ManagerEvent.ADDED, ManagerEvent.UPDATED,
                                     ManagerEvent.UPDATED, ManagerEvent.REMOVED]
    history = [e.event for e in manager.recent_history()]
    assert history == [HistoryEvent.REMOVED, HistoryEvent.RESUMED, HistoryEvent.PAUSED, HistoryEvent.ADDED]


def test_broken_listener_does_not_break_manager(manager):
    manager.add_listener(lambda e, i: 1 / 0)
    item = manager.add_download("https://example.com/a.zip")
    assert manager.get(item.id).status is S.QUEUED


def test_pause_resume_all_and_retry(manager):
    a = manager.add_download("https://example.com/a.zip")
    b = manager.add_download("https://example.com/b.zip")
    assert {i.id for i in manager.pause_all()} == {a.id, b.id}
    assert all(i.status is S.PAUSED for i in manager.items())
    assert {i.id for i in manager.resume_all()} == {a.id, b.id}
    # retry only applies to failed downloads
    assert manager.retry([a.id]) == []
    manager._queue.transition(a.id, S.DOWNLOADING)
    manager.report_failed(a.id, "HTTP 500")
    assert manager.get(a.id).error == "HTTP 500"
    assert [i.id for i in manager.retry([a.id])] == [a.id]
    assert manager.get(a.id).status is S.QUEUED and manager.get(a.id).error is None


def test_unknown_ids_are_ignored(manager):
    assert manager.pause([999]) == []
    assert manager.remove([999]) == []


def test_no_engine_means_nothing_starts(manager):
    manager.add_download("https://example.com/a.zip")
    assert not manager.engine_available
    assert manager.items()[0].status is S.QUEUED


def test_engine_scheduling(db, config, engine):
    config.update(max_concurrent_downloads=2)
    manager = DownloadManager(db, config, engine)
    a = manager.add_download("https://example.com/a.zip")
    b = manager.add_download("https://example.com/b.zip", priority=Priority.HIGH)
    c = manager.add_download("https://example.com/c.zip")
    assert engine.started == [a.id, b.id]
    assert manager.get(c.id).status is S.QUEUED

    manager.report_progress(a.id, 50, 100, transferred=50, seconds=1.0)
    assert manager.get(a.id).progress == 0.5
    manager.report_completed(a.id)
    assert engine.started == [a.id, b.id, c.id]

    manager.pause([b.id])
    assert engine.stopped == [b.id]
    stats = manager.stats()
    assert stats.completed == 1 and stats.paused == 1 and stats.active_downloads == 1
    assert stats.total_downloaded == 50 and stats.average_speed == 50.0


def test_restart_recovers_running_downloads(db, config, engine):
    first = DownloadManager(db, config, engine)
    item = first.add_download("https://example.com/a.zip")
    assert first.get(item.id).status is S.DOWNLOADING
    second = DownloadManager(db, config)  # simulated restart, no engine
    assert second.get(item.id).status is S.QUEUED


def test_queue_management_events(manager):
    events = []
    manager.add_listener(lambda e, i: events.append(e))
    q = manager.create_queue("Night", 1)
    item = manager.add_download("https://example.com/a.zip", queue_id=q.id)
    manager.delete_queue(q.id)
    assert manager.get(item.id).queue_id == manager.default_queue_id
    assert events.count(ManagerEvent.QUEUES_CHANGED) == 2
