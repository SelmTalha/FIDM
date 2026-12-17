from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest

from core.models import Category, DownloadItem, DownloadStatus, Priority
from core.storage.database import SCHEMA_VERSION, Database, DatabaseError
from core.storage.history import HistoryEvent, HistoryStore


def test_schema_created(db):
    assert db.schema_version == SCHEMA_VERSION


def test_download_round_trip(db):
    queue_id = db.insert_queue("Q", 2)
    item = DownloadItem(url="https://example.com/a.mp4", file_name="a.mp4", save_dir="C:\\dl",
                        category=Category.VIDEO, priority=Priority.HIGH, queue_id=queue_id,
                        resolution="1920x1080")
    item.id = db.insert_download(item)
    loaded = db.get_download(item.id)
    assert loaded == item

    db.update_download(item.id, status=DownloadStatus.PAUSED, downloaded=10)
    loaded = db.get_download(item.id)
    assert loaded.status is DownloadStatus.PAUSED and loaded.downloaded == 10

    with pytest.raises(KeyError):
        db.update_download(item.id, id=5)

    db.delete_download(item.id)
    assert db.get_download(item.id) is None


def test_data_survives_reopen(tmp_path):
    path = tmp_path / "x.db"
    first = Database(path)
    first.insert_queue("Persisted", 1)
    first.close()
    second = Database(path)
    assert [q.name for q in second.list_queues()] == ["Persisted"]
    second.close()


def test_newer_schema_refused(tmp_path):
    path = tmp_path / "x.db"
    db = Database(path)
    db.execute("UPDATE schema_version SET version = ?", (SCHEMA_VERSION + 1,))
    db.close()
    with pytest.raises(DatabaseError):
        Database(path)


def test_duplicate_queue_name(db):
    db.insert_queue("Main", 1)
    with pytest.raises(DatabaseError):
        db.insert_queue("main", 1)


def test_history_events_and_transfer(db):
    history = HistoryStore(db)
    history.record(1, "a.zip", HistoryEvent.ADDED)
    history.record(1, "a.zip", HistoryEvent.COMPLETED)
    recent = history.recent()
    assert [e.event for e in recent] == [HistoryEvent.COMPLETED, HistoryEvent.ADDED]

    today = date.today()
    noon = datetime.combine(today, datetime.min.time()).replace(hour=12).timestamp()
    history.add_transfer(1000, 2.0, when=noon)
    history.add_transfer(500, 1.0, when=noon)
    history.add_transfer(300, 1.0, when=noon - 2 * 86400)
    series = history.daily_transfer(days=7, today=today)
    assert len(series) == 7
    assert series[-1] == (today, 1500)
    assert series[-3] == (today - timedelta(days=2), 300)
    assert history.totals() == (1800, 4.0)
    with pytest.raises(ValueError):
        history.add_transfer(-1, 0)
