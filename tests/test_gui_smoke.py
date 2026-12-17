"""Smoke tests: the main window builds and reflects manager changes (no display needed)."""

from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")
from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from core.paths import AppPaths  # noqa: E402
from desktop.bridge import ManagerBridge  # noqa: E402
from desktop.components.download_table_model import Column  # noqa: E402
from desktop.ui.formatting import human_duration, human_size  # noqa: E402
from desktop.ui.main_window import MainWindow  # noqa: E402
from desktop.ui.theme import apply_theme  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    apply_theme(app)
    return app


@pytest.fixture
def window(qapp, manager, config, tmp_path):
    bridge = ManagerBridge(manager)
    win = MainWindow(manager, config, AppPaths(tmp_path), bridge)
    win.show()
    yield win
    win.close()
    bridge.detach()


def test_views_filter_and_columns(qapp, window, manager):
    view = window.downloads
    window.show_view("all")
    assert view.proxy.rowCount() == 0

    video = manager.add_download("https://example.com/clip.mp4")
    manager.add_download("https://example.com/doc.pdf")
    qapp.processEvents()
    assert view.proxy.rowCount() == 2

    window.show_view("video")
    assert view.proxy.rowCount() == 1
    assert not view.table.isColumnHidden(Column.RESOLUTION)
    window.show_view("document")
    assert view.proxy.rowCount() == 1
    assert view.table.isColumnHidden(Column.RESOLUTION)

    window.show_view("all")
    window.search.setText("doc")
    assert view.proxy.rowCount() == 1
    window.search.clear()

    manager.pause([video.id])
    qapp.processEvents()
    window.show_view("unfinished")
    assert view.proxy.rowCount() == 2
    window.show_view("finished")
    assert view.proxy.rowCount() == 0

    for key in ("dashboard", "queues", "scheduler", "browser", "settings", "all"):
        window.show_view(key)
        qapp.processEvents()


def test_checkbox_selects_and_toolbar_follows(qapp, window, manager):
    a = manager.add_download("https://example.com/a.zip")
    manager.add_download("https://example.com/b.zip")
    qapp.processEvents()
    window.show_view("all")
    table = window.downloads.table
    assert not window.stop_button.isEnabled()

    def click_checkbox(row):
        rect = table.visualRect(window.downloads.proxy.index(row, Column.SELECT))
        QTest.mouseClick(table.viewport(), Qt.MouseButton.LeftButton, pos=rect.center())

    click_checkbox(0)
    click_checkbox(1)
    assert len(window.downloads.selected_items()) == 2
    assert window.downloads.select_all.isChecked()
    assert window.stop_button.isEnabled()

    window.stop_button.click()
    qapp.processEvents()
    assert manager.get(a.id).status.value == "paused"
    assert window.resume_button.isEnabled()

    click_checkbox(0)
    assert len(window.downloads.selected_items()) == 1


def test_browser_request_opens_prefilled_dialog(qapp, window, manager, tmp_path):
    from desktop.browser_link import BrowserLink
    from desktop.dialogs.add_url_dialog import AddUrlDialog

    link = BrowserLink(AppPaths(tmp_path))
    requests = []
    link.downloadRequested.connect(requests.append)
    assert link.handle({"type": "download", "url": "javascript:x"})["ok"] is False
    reply = link.handle({"type": "download", "url": "https://cdn.example.com/v/12345?sig=1",
                         "source": "video", "page_url": "https://example.com/watch",
                         "file_name": "Nice: video?", "mime": "video/mp4", "cookies": "s=1"})
    qapp.processEvents()
    assert reply == {"ok": True} and len(requests) == 1

    window.handle_browser_request(requests[0])
    qapp.processEvents()
    dialog = next(w for w in qapp.topLevelWidgets() if isinstance(w, AddUrlDialog) and w.isVisible())
    assert dialog.name_edit.text() == "Nice_ video_"
    dialog.add_button.click()
    qapp.processEvents()
    item = manager.items()[-1]
    assert item.file_name == "Nice_ video_.mp4" and item.category.value == "video"
    assert item.page_url == "https://example.com/watch"
    assert manager.session_headers(item.id)["Cookie"] == "s=1"


def test_formatting():
    assert human_size(None) == "—"
    assert human_size(512) == "512 B"
    assert human_size(1536) == "1.5 KB"
    assert human_size(5 * 1024 ** 3) == "5.0 GB"
    assert human_duration(59) == "59s"
    assert human_duration(3725) == "1h 02m"


def test_close_hides_to_tray_and_exit_quits(qapp, window, config):
    class FakeTray:
        told = 0

        def tell_still_running(self):
            self.told += 1

    tray = FakeTray()
    window.set_tray(tray)
    window.show()
    qapp.processEvents()
    window.close()
    qapp.processEvents()
    assert not window.isVisible() and tray.told == 1  # still running, only hidden
    window.bring_to_front()
    assert window.isVisible()
    config.update(close_to_tray=False)
    window.close()
    qapp.processEvents()
    assert not window.isVisible() and tray.told == 1  # option off: a real close


def test_stream_request_offers_the_source_qualities(qapp, manager, monkeypatch):
    import time

    from core.ipc.protocol import parse_download
    from desktop.dialogs import add_url_dialog
    from desktop.dialogs.add_url_dialog import AddUrlDialog

    seen = {}

    def fake_analyze(urls, headers):
        seen.update(urls=list(urls), headers=headers)
        return {"ok": True, "url": urls[0], "stream": "hls", "duration": 60.0, "qualities": [
            {"id": "1080p", "label": "1080p", "height": 1080, "size": 50_000_000},
            {"id": "816p", "label": "816p", "height": 816, "size": 30_000_000},
            {"id": "audio", "label": "Audio only", "height": None, "size": 1_000_000}]}

    monkeypatch.setattr(add_url_dialog, "analyze_streams", fake_analyze)
    request = parse_download({"type": "download", "url": "https://cdn.example.com/v/master.m3u8?t=1",
                              "source": "video", "page_url": "https://example.com/watch",
                              "file_name": "Film.mp4", "stream": "hls", "quality": "816p",
                              "cookies": "s=1"})
    dialog = AddUrlDialog(manager, request=request)
    assert not dialog.add_button.isEnabled()  # waits for the quality list
    deadline = time.monotonic() + 5
    while dialog.quality_combo.count() == 0 and time.monotonic() < deadline:
        qapp.processEvents()
        time.sleep(0.02)
    assert [dialog.quality_combo.itemData(i) for i in range(3)] == ["1080p", "816p", "audio"]
    assert dialog.quality_combo.currentData() == "816p"  # what was chosen in the browser
    assert seen["headers"]["Referer"] == "https://example.com/watch"
    assert seen["headers"]["Cookie"] == "s=1"
    assert dialog.add_button.isEnabled() and dialog.name_edit.text() == "Film.mp4"
    dialog.quality_combo.setCurrentIndex(2)
    assert dialog.name_edit.text() == "Film.m4a"
    dialog.quality_combo.setCurrentIndex(0)
    dialog.later_button.click()
    item = manager.items()[-1]
    assert (item.stream_kind, item.stream_quality, item.resolution) == ("hls", "1080p", "1080p")
    assert item.file_name == "Film.mp4" and item.media_format == "HLS"
