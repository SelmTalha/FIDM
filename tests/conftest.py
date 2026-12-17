from __future__ import annotations

import pytest

from core.config import ConfigManager
from core.downloader.download_manager import DownloadManager
from core.storage.database import Database


@pytest.fixture
def db(tmp_path):
    database = Database(tmp_path / "fidm.db")
    yield database
    database.close()


@pytest.fixture
def config(tmp_path):
    manager = ConfigManager(tmp_path / "config.json")
    manager.update(download_dir=str(tmp_path / "downloads"))
    return manager


@pytest.fixture
def manager(db, config):
    return DownloadManager(db, config)


class FakeEngine:
    """Records calls; used to test scheduling without network access."""

    def __init__(self):
        self.started: list[int] = []
        self.stopped: list[int] = []
        self.discarded: list[int] = []
        self.manager = None

    def bind(self, manager):
        self.manager = manager

    def discard(self, item):
        self.discarded.append(item.id)

    def start(self, item):
        self.started.append(item.id)

    def stop(self, download_id):
        self.stopped.append(download_id)

    def stats(self, download_id):
        return None


@pytest.fixture
def engine():
    return FakeEngine()
