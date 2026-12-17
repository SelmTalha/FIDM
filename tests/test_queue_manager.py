from __future__ import annotations

import pytest

from core.downloader.queue_manager import DEFAULT_QUEUE_NAME, InvalidTransition, QueueError, QueueManager
from core.models import DownloadItem, DownloadStatus, Priority

S = DownloadStatus


def make(qm: QueueManager, name: str, **kw) -> DownloadItem:
    return qm.add(DownloadItem(url=f"https://example.com/{name}", file_name=name, save_dir="C:\\dl", **kw))


@pytest.fixture
def qm(db):
    limit = {"value": 3}
    manager = QueueManager(db, lambda: limit["value"])
    manager.limit = limit
    return manager


def test_default_queue_created_once(db):
    first = QueueManager(db, lambda: 3)
    second = QueueManager(db, lambda: 3)
    assert [q.name for q in second.queues()] == [DEFAULT_QUEUE_NAME]
    assert first.default_queue_id == second.default_queue_id


def test_add_assigns_default_queue_and_returns_copy(qm):
    item = make(qm, "a.zip")
    assert item.id is not None and item.queue_id == qm.default_queue_id
    item.file_name = "mutated"
    assert qm.get(item.id).file_name == "a.zip"


def test_transitions(qm):
    item = make(qm, "a.zip")
    qm.transition(item.id, S.DOWNLOADING)
    failed = qm.transition(item.id, S.FAILED, error="HTTP 404")
    assert failed.error == "HTTP 404"
    requeued = qm.transition(item.id, S.QUEUED)
    assert requeued.error is None
    qm.transition(item.id, S.DOWNLOADING)
    done = qm.transition(item.id, S.COMPLETED)
    assert done.completed_at is not None
    with pytest.raises(InvalidTransition):
        qm.transition(item.id, S.QUEUED)


def test_paused_cannot_jump_to_downloading(qm):
    item = make(qm, "a.zip", status=S.PAUSED)
    with pytest.raises(InvalidTransition):
        qm.transition(item.id, S.DOWNLOADING)


def test_runnable_order_and_limits(qm):
    low = make(qm, "low", priority=Priority.LOW)
    n1 = make(qm, "n1")
    high = make(qm, "high", priority=Priority.HIGH)
    n2 = make(qm, "n2")
    make(qm, "paused", status=S.PAUSED)
    order = [i.id for i in qm.runnable()]
    assert order == [high.id, n1.id, n2.id]  # global limit 3

    qm.limit["value"] = 10
    # the default queue's own limit (3) still applies
    assert [i.id for i in qm.runnable()] == [high.id, n1.id, n2.id]
    qm.set_queue_concurrency(qm.default_queue_id, 10)
    assert [i.id for i in qm.runnable()] == [high.id, n1.id, n2.id, low.id]

    qm.transition(high.id, S.DOWNLOADING)
    qm.limit["value"] = 2
    assert [i.id for i in qm.runnable()] == [n1.id]


def test_per_queue_limit(qm):
    qm.limit["value"] = 10
    small = qm.create_queue("Small", 1)
    a = make(qm, "a", queue_id=small.id)
    b = make(qm, "b", queue_id=small.id)
    c = make(qm, "c")
    assert [i.id for i in qm.runnable()] == [a.id, c.id]
    qm.transition(a.id, S.DOWNLOADING)
    assert [i.id for i in qm.runnable()] == [c.id]
    qm.set_queue_concurrency(small.id, 2)
    assert [i.id for i in qm.runnable()] == [b.id, c.id]


def test_recover_interrupted(db):
    qm = QueueManager(db, lambda: 3)
    item = make(qm, "a")
    qm.transition(item.id, S.DOWNLOADING)
    reopened = QueueManager(db, lambda: 3)
    assert reopened.recover_interrupted() == [item.id]
    assert reopened.get(item.id).status is S.QUEUED


def test_remove_running_refused(qm):
    item = make(qm, "a")
    qm.transition(item.id, S.DOWNLOADING)
    with pytest.raises(QueueError):
        qm.remove(item.id)


def test_queue_crud(qm):
    q = qm.create_queue("  Night  ", 2)
    assert q.name == "Night"
    with pytest.raises(QueueError):
        qm.create_queue("night")
    with pytest.raises(QueueError):
        qm.create_queue("")
    with pytest.raises(QueueError):
        qm.create_queue("x", 0)
    renamed = qm.rename_queue(q.id, "Overnight")
    assert renamed.name == "Overnight"

    item = make(qm, "a", queue_id=q.id)
    moved = qm.delete_queue(q.id)
    assert moved == [item.id]
    assert qm.get(item.id).queue_id == qm.default_queue_id
    with pytest.raises(QueueError):
        qm.delete_queue(qm.default_queue_id)
    with pytest.raises(QueueError):
        make(qm, "b", queue_id=q.id)
