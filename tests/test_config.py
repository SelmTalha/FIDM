from __future__ import annotations

import json

import pytest

from core.config import AppConfig, ConfigManager


def test_creates_defaults(tmp_path):
    path = tmp_path / "config.json"
    manager = ConfigManager(path)
    assert manager.config == AppConfig()
    assert json.loads(path.read_text(encoding="utf-8"))["max_concurrent_downloads"] == 3


def test_update_persists_and_notifies(tmp_path):
    path = tmp_path / "config.json"
    manager = ConfigManager(path)
    seen = []
    manager.add_listener(lambda old, new: seen.append((old.max_concurrent_downloads, new.max_concurrent_downloads)))
    manager.update(max_concurrent_downloads=5)
    assert seen == [(3, 5)]
    assert ConfigManager(path).config.max_concurrent_downloads == 5
    manager.update(max_concurrent_downloads=5)  # no change, no notification
    assert len(seen) == 1


def test_values_are_clamped(tmp_path):
    manager = ConfigManager(tmp_path / "config.json")
    cfg = manager.update(max_concurrent_downloads=999, connections_per_download=0, log_level="nonsense")
    assert cfg.max_concurrent_downloads == 16
    assert cfg.connections_per_download == 1
    assert cfg.log_level == "INFO"


def test_unknown_key_rejected(tmp_path):
    with pytest.raises(KeyError):
        ConfigManager(tmp_path / "config.json").update(no_such_setting=1)


def test_wrong_types_fall_back_to_defaults(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"max_concurrent_downloads": "7", "confirm_delete": 1,
                                "use_category_folders": False, "extra": True}), encoding="utf-8")
    cfg = ConfigManager(path).config
    assert cfg.max_concurrent_downloads == 3
    assert cfg.confirm_delete is True
    assert cfg.use_category_folders is False


def test_corrupt_file_is_backed_up(tmp_path):
    path = tmp_path / "config.json"
    path.write_text("{not json", encoding="utf-8")
    manager = ConfigManager(path)
    assert manager.config == AppConfig()
    assert (tmp_path / "config.corrupt.json").read_text(encoding="utf-8") == "{not json"
