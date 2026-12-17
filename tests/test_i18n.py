"""Interface language: every UI text has a Turkish translation, placeholders
match, core messages are translated, and the setting is stored."""

from __future__ import annotations

import ast
import os
import string
from pathlib import Path

import pytest

from core.models import Category, DownloadStatus, Priority
from core.storage.history import HistoryEvent
from desktop import i18n
from desktop.i18n_tr import TR

DESKTOP = Path(__file__).resolve().parents[1] / "desktop"


@pytest.fixture(autouse=True)
def english_afterwards():
    yield
    i18n.set_language("en")


def _tr_literals() -> dict[str, str]:
    found = {}
    for path in DESKTOP.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "tr"
                    and node.args and isinstance(node.args[0], ast.Constant)
                    and isinstance(node.args[0].value, str)):
                found[node.args[0].value] = f"{path.name}:{node.lineno}"
    return found


def _label_tables() -> list[str]:
    from desktop.components.delegates import CATEGORY_LABELS
    from desktop.components.download_table_model import HEADERS
    from desktop.components.nav_panel import NAV_ITEMS
    from desktop.ui.browser_page import _STEPS
    from desktop.ui.downloads_page import _VIEW_TITLES
    from desktop.ui.queues_page import _HEADERS

    labels = [label for _, _, label, _ in NAV_ITEMS]
    labels += list(HEADERS.values()) + list(CATEGORY_LABELS.values()) + list(_VIEW_TITLES.values())
    labels += list(_STEPS) + list(_HEADERS)
    labels += [c.label for c in Category] + [s.label for s in DownloadStatus]
    labels += [p.label for p in Priority] + [e.label for e in HistoryEvent]
    return labels


def test_every_interface_text_has_a_turkish_translation():
    missing = [f"{where}: {text!r}" for text, where in _tr_literals().items() if text not in TR]
    missing += [repr(label) for label in _label_tables() if label and label not in TR]
    assert not missing, "untranslated:\n" + "\n".join(missing)


def test_placeholders_match():
    def fields(text):
        return {name for _, name, _, _ in string.Formatter().parse(text) if name}
    wrong = [key for key, value in TR.items() if fields(key) != fields(value)]
    assert not wrong


def test_tr_switches_language_and_falls_back():
    assert i18n.tr("Delete") == "Delete"
    i18n.set_language("tr")
    assert i18n.tr("Delete") == "Sil"
    assert i18n.tr("{count} active", count=3) == "3 etkin"
    assert i18n.tr("Not a known text") == "Not a known text"
    i18n.set_language("xx")
    assert i18n.language() == "en"


@pytest.mark.parametrize("english, turkish", [
    ("The file was not found on the server (HTTP 404).", "Dosya sunucuda bulunamadı (HTTP 404)."),
    ("Could not connect to the server. (gave up after 5 retries)",
     "Sunucuya bağlanılamadı. (5 denemeden sonra vazgeçildi)"),
    ("Server error (HTTP 502 Bad Gateway).", "Sunucu hatası (HTTP 502 Bad Gateway)."),
    ("'ftp:' links are not supported; use http or https.",
     "'ftp:' bağlantıları desteklenmiyor; http veya https kullan."),
    ("This video is protected by DRM. FIDM does not download protected media.",
     "Bu video DRM ile korunuyor. FIDM korumalı içerikleri indirmez."),
    ("A part of the stream could not be loaded (HTTP 403). (gave up after 5 retries)",
     "Akışın bir parçası yüklenemedi (HTTP 403). (5 denemeden sonra vazgeçildi)"),
    ("Something nobody translated", "Something nobody translated"),
])
def test_core_messages_are_translated(english, turkish):
    i18n.set_language("tr")
    assert i18n.tr_message(english) == turkish


def test_language_setting_is_validated(config):
    assert config.config.language == "en"
    config.update(language="tr")
    assert config.config.language == "tr"
    config.update(language="de")
    assert config.config.language == "en"


def test_window_in_turkish(manager, config, tmp_path):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    widgets = pytest.importorskip("PySide6.QtWidgets")
    from core.paths import AppPaths
    from desktop.bridge import ManagerBridge
    from desktop.ui.main_window import MainWindow

    app = widgets.QApplication.instance() or widgets.QApplication([])  # noqa: F841
    i18n.set_language("tr")
    bridge = ManagerBridge(manager)
    window = MainWindow(manager, config, AppPaths(tmp_path), bridge)
    try:
        menus = [action.text() for action in window.menu_bar.actions()]
        assert menus == ["Görevler", "Dosya", "İndirmeler", "Görünüm", "Yardım"]
        assert window.delete_button.text() == "Sil"
        assert window.search.placeholderText() == "Listede ara"
    finally:
        window.close()
        bridge.detach()
