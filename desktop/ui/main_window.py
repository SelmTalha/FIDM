"""FIDM main window.

Layout: a header (logo, menus, search), a left column (navigation panel and
disk-space card) and the content panel (toolbar above the download list or
one of the other pages).
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QByteArray, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenuBar,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from core import RELEASE_LABEL, __version__, updater
from core.config import ConfigManager
from core.downloader.download_manager import DownloadManager
from core.ipc.protocol import DownloadRequest
from core.models import DownloadStatus
from core.paths import AppPaths
from core.scheduler import ScheduleManager
from desktop.bridge import ManagerBridge
from desktop.components.disk_card import DiskCard
from desktop.components.download_table_model import DownloadTableModel, view_accepts
from desktop.components.logo import LogoMark
from desktop.components.nav_panel import NAV_ITEMS, NavPanel
from desktop.components.toolbar import AddUrlBar, toolbar_button, toolbar_separator
from desktop.dialogs.add_url_dialog import AddUrlDialog
from desktop.dialogs.update_dialog import UpdateDialog, version_text
from desktop.settings.settings_page import SettingsPage
from desktop.ui.browser_page import BrowserPage
from desktop.ui.dashboard_page import DashboardPage
from desktop.ui.downloads_page import DownloadsView
from desktop.ui.icons import Glyph, icon_style
from desktop.ui.page import Page
from desktop.ui.queues_page import QueuesPage
from desktop.ui.scheduler_page import SchedulerPage
from desktop.ui.shell import reveal_in_explorer
from desktop.ui.theme import Colors
from desktop.ui.win_effects import apply_dark_title_bar
from desktop.i18n import tr

S = DownloadStatus
LIST_VIEWS = {key for key, *_ in NAV_ITEMS} - {"dashboard"}


class MainWindow(QMainWindow):
    restartRequested = Signal()

    def __init__(self, manager: DownloadManager, config: ConfigManager, paths: AppPaths,
                 bridge: ManagerBridge, scheduler: ScheduleManager | None = None) -> None:
        super().__init__()
        self._manager = manager
        self._config = config
        self._paths = paths
        self._scheduler = scheduler or ScheduleManager(paths.root / "schedules.json", manager)
        self._title_bar_styled = False
        self._current_page = "all"

        self.setWindowTitle(f"FIDM — {tr('Free Internet Download Manager')} {__version__}")
        self.resize(1440, 880)
        self.setMinimumSize(1180, 700)
        self.setAcceptDrops(True)

        self.model = DownloadTableModel(manager, bridge, self)

        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(18, 8, 18, 18)
        root.setSpacing(14)
        self.setCentralWidget(central)

        # header: logo, menus, search
        header = QHBoxLayout()
        header.setSpacing(10)
        header.addWidget(LogoMark(30))
        title = QLabel("FIDM")
        title.setStyleSheet("font-size: 13pt; font-weight: 700;")
        header.addWidget(title)
        version = QLabel(f"v{__version__} {RELEASE_LABEL}".strip())
        version.setStyleSheet(f"font-size: 8.5pt; color: {Colors.TEXT_MUTED}; background: {Colors.SURFACE_ALT};"
                              "border-radius: 8px; padding: 2px 8px;")
        version.setToolTip(tr("Free Internet Download Manager"))
        version.setFixedHeight(20)
        header.addWidget(version, 0, Qt.AlignmentFlag.AlignVCenter)
        header.addSpacing(18)
        self.menu_bar = QMenuBar()
        self.menu_bar.setNativeMenuBar(False)
        header.addWidget(self.menu_bar)
        header.addStretch()
        # Shown when GitHub has a newer FIDM (startup check or Help → Check for Updates).
        self.update_button = QPushButton("")
        self.update_button.setObjectName("Primary")
        self.update_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.update_button.setFixedHeight(36)
        self.update_button.hide()
        self.update_button.clicked.connect(lambda: self.check_for_updates(self._available_release))
        self._available_release: updater.Release | None = None
        header.addWidget(self.update_button)
        header.addSpacing(8)
        search_box = QFrame()
        search_box.setObjectName("SearchBox")
        search_box.setFixedSize(330, 48)
        search_layout = QHBoxLayout(search_box)
        search_layout.setContentsMargins(16, 0, 14, 0)
        search_icon = QLabel(Glyph.SEARCH)
        search_icon.setStyleSheet(icon_style(17, Colors.TEXT_SOFT))
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("Search in the List"))
        self.search.setClearButtonEnabled(True)
        search_layout.addWidget(search_icon)
        search_layout.addSpacing(8)
        search_layout.addWidget(self.search)
        header.addWidget(search_box)
        root.addLayout(header)

        # body
        body = QHBoxLayout()
        body.setSpacing(16)
        left = QVBoxLayout()
        left.setSpacing(16)
        self.nav = NavPanel()
        self.disk = DiskCard()
        left.addWidget(self.nav)
        left.addStretch()
        left.addWidget(self.disk)
        left_holder = QWidget()
        left_holder.setFixedWidth(272)
        left_holder.setLayout(left)
        left.setContentsMargins(0, 0, 0, 0)
        body.addWidget(left_holder)

        content = QFrame()
        content.setObjectName("ContentPanel")
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)

        toolbar = QHBoxLayout()
        toolbar.setContentsMargins(18, 16, 18, 14)
        toolbar.setSpacing(4)
        self.add_bar = AddUrlBar()
        toolbar.addWidget(self.add_bar, 3)
        toolbar.addSpacing(12)
        toolbar.addWidget(toolbar_separator())
        toolbar.addSpacing(8)
        self.resume_button = toolbar_button(tr("Resume"), Glyph.PLAY, tr("Resume the selected downloads"))
        self.stop_button = toolbar_button(tr("Stop"), Glyph.STOP, tr("Stop the selected downloads"))
        self.stop_all_button = toolbar_button(tr("Stop All"), Glyph.STOP_ALL, tr("Stop every running or queued download"))
        self.delete_button = toolbar_button(tr("Delete"), Glyph.DELETE, tr("Remove the selected downloads from the list"))
        self.options_button = toolbar_button(tr("Options"), Glyph.SETTINGS, checkable=True)
        self.queues_button = toolbar_button(tr("Queues"), Glyph.QUEUE, checkable=True)
        self.scheduler_button = toolbar_button(tr("Scheduler"), Glyph.CALENDAR, checkable=True)
        self.browser_button = toolbar_button(tr("Browser"), Glyph.GLOBE, tr("Browser integration"), checkable=True)
        for widget in (self.resume_button, self.stop_button, self.stop_all_button):
            toolbar.addWidget(widget)
        toolbar.addSpacing(8)
        toolbar.addWidget(toolbar_separator())
        toolbar.addSpacing(8)
        for widget in (self.delete_button, self.options_button, self.queues_button,
                       self.scheduler_button, self.browser_button):
            toolbar.addWidget(widget)
        toolbar.addStretch(1)
        content_layout.addLayout(toolbar)
        rule = QFrame()
        rule.setObjectName("HorizontalRule")
        rule.setFixedHeight(1)
        content_layout.addWidget(rule)

        self.stack = QStackedWidget()
        content_layout.addWidget(self.stack, 1)
        body.addWidget(content, 1)
        root.addLayout(body, 1)

        # pages
        self.downloads = DownloadsView(manager, config, self.model)
        self.pages: dict[str, QWidget] = {"downloads": self.downloads}
        self.pages["dashboard"] = DashboardPage(manager, bridge)
        self.pages["queues"] = QueuesPage(manager, bridge)
        self.pages["scheduler"] = SchedulerPage(manager, self._scheduler, bridge)
        self.pages["browser"] = BrowserPage(paths)
        self.pages["settings"] = SettingsPage(config, paths)
        self.pages["settings"].restartRequested.connect(self.restartRequested)
        self.pages["settings"].checkUpdatesRequested.connect(lambda: self.check_for_updates())
        for page in self.pages.values():
            self.stack.addWidget(page)
        self._page_buttons = {
            "settings": self.options_button, "queues": self.queues_button,
            "scheduler": self.scheduler_button, "browser": self.browser_button,
        }

        self._build_menus()

        # wiring
        self.nav.viewSelected.connect(self.show_view)
        for key, button in self._page_buttons.items():
            button.clicked.connect(lambda _=False, k=key: self.show_view(k))
        self.add_bar.submitted.connect(self.add_url)
        self.search.textChanged.connect(self._on_search)
        self.resume_button.clicked.connect(self.downloads.resume_selected)
        self.stop_button.clicked.connect(self.downloads.stop_selected)
        self.stop_all_button.clicked.connect(self._manager.pause_all)
        self.delete_button.clicked.connect(self.downloads.delete_selected)
        self.downloads.table.selectionModel().selectionChanged.connect(self._update_actions)
        self.disk.openFolderRequested.connect(self._open_download_folder)
        bridge.changed.connect(self._on_manager_changed)
        config.add_listener(lambda old, new: self._refresh_disk())

        add_action = QAction(tr("Add URL"), self)
        add_action.setShortcut(QKeySequence.StandardKey.New)
        add_action.triggered.connect(lambda: self.add_url(""))
        self.addAction(add_action)

        self._live_timer = QTimer(self)
        self._live_timer.setInterval(1000)
        self._live_timer.timeout.connect(self._tick)
        self._live_timer.start()
        self._disk_timer = QTimer(self)
        self._disk_timer.setInterval(30_000)
        self._disk_timer.timeout.connect(self._refresh_disk)
        self._disk_timer.start()

        self._restore_state()
        self._refresh_disk()
        self._on_manager_changed()

    # -- menus -------------------------------------------------------------

    def _build_menus(self) -> None:
        mb = self.menu_bar
        tasks = mb.addMenu(tr("Tasks"))
        tasks.addAction(tr("Add URL…"), lambda: self.add_url(""), QKeySequence.StandardKey.New)
        tasks.addSeparator()
        tasks.addAction(tr("Exit"), self.quit_app, QKeySequence("Ctrl+Q"))

        files = mb.addMenu(tr("File"))
        files.addAction(tr("Open Download Folder"), self._open_download_folder)
        files.addAction(tr("Open Data Folder"), lambda: reveal_in_explorer(self._paths.root))

        downloads = mb.addMenu(tr("Downloads"))
        downloads.addAction(tr("Resume"), self.downloads.resume_selected)
        downloads.addAction(tr("Stop"), self.downloads.stop_selected)
        downloads.addSeparator()
        downloads.addAction(tr("Resume All"), self._manager.resume_all)
        downloads.addAction(tr("Stop All"), self._manager.pause_all)
        downloads.addAction(tr("Retry All Failed"), lambda: self._manager.retry(
            [i.id for i in self._manager.items() if i.status is S.FAILED]))
        downloads.addSeparator()
        downloads.addAction(tr("Delete"), self.downloads.delete_selected)
        downloads.addAction(tr("Remove Finished From List"), self._remove_finished)

        view = mb.addMenu(tr("View"))
        for key, label in (("dashboard", tr("Dashboard")), ("all", tr("All Downloads")),
                           ("unfinished", tr("Unfinished")), ("finished", tr("Finished"))):
            view.addAction(label, lambda k=key: self.show_view(k))
        view.addSeparator()
        for key, label in (("queues", tr("Queues")), ("scheduler", tr("Scheduler")),
                           ("browser", tr("Browser Integration")), ("settings", tr("Options"))):
            view.addAction(label, lambda k=key: self.show_view(k))

        help_menu = mb.addMenu(tr("Help"))
        help_menu.addAction(tr("Check for Updates…"), lambda: self.check_for_updates())
        help_menu.addSeparator()
        help_menu.addAction(tr("Open Log Folder"), lambda: reveal_in_explorer(self._paths.log_dir))
        help_menu.addAction(tr("About FIDM"), self._about)

    # -- navigation --------------------------------------------------------

    def show_view(self, key: str) -> None:
        if key in LIST_VIEWS:
            self.downloads.set_view(key)
            self.stack.setCurrentWidget(self.downloads)
            self.nav.select(key)
        elif key in self.pages:
            self.stack.setCurrentWidget(self.pages[key])
            self.nav.select(key if key == "dashboard" else None)
            page = self.pages[key]
            if isinstance(page, Page):
                page.on_shown()
        else:
            return self.show_view("all")
        for page_key, button in self._page_buttons.items():
            button.setChecked(page_key == key)
        self._current_page = key
        self._update_actions()

    def _on_search(self, text: str) -> None:
        if self.stack.currentWidget() is not self.downloads:
            self.show_view("all")
        self.downloads.set_search(text)

    # -- actions -----------------------------------------------------------

    def add_url(self, url: str = "") -> None:
        dialog = AddUrlDialog(self._manager, url, self)
        if dialog.exec() and dialog.added_item is not None:
            if self.stack.currentWidget() is not self.downloads or \
                    not view_accepts(self.downloads.proxy.view, dialog.added_item):
                self.show_view("all")

    def set_tray(self, tray) -> None:
        """With a tray icon, closing the window only hides it (if enabled)."""
        self._tray = tray

    def quit_app(self) -> None:
        """Really exit FIDM (menu Exit, tray Exit FIDM, restart)."""
        self._quitting = True
        self.close()
        QApplication.quit()

    def bring_to_front(self) -> None:
        if self.isMinimized():
            self.showNormal()
        self.show()
        self.raise_()
        self.activateWindow()

    def handle_browser_request(self, request: DownloadRequest) -> None:
        """A download sent by the browser extension: confirm it like IDM does."""
        self.bring_to_front()
        dialog = AddUrlDialog(self._manager, parent=self, request=request)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)

        def finished(result: int) -> None:
            if result and dialog.added_item is not None and (
                    self.stack.currentWidget() is not self.downloads
                    or not view_accepts(self.downloads.proxy.view, dialog.added_item)):
                self.show_view("all")

        dialog.finished.connect(finished)
        dialog.open()
        dialog.raise_()
        dialog.activateWindow()

    def _remove_finished(self) -> None:
        finished = [i.id for i in self._manager.items() if i.status is S.COMPLETED]
        if finished:
            self._manager.remove(finished)

    def _open_download_folder(self) -> None:
        folder = Path(self._config.config.download_dir)
        folder.mkdir(parents=True, exist_ok=True)
        reveal_in_explorer(folder)

    def _about(self) -> None:
        QMessageBox.about(
            self, tr("About FIDM"),
            f"<b>FIDM — {tr('Free Internet Download Manager')}</b><br>{tr('Version')} {version_text()}<br><br>"
            f"{tr('Multi-connection downloads with pause and resume, a browser extension and HLS/DASH video streams.')}<br><br>"
            f"{tr('Developed by Selim Talha Çağlar with Claude.')}<br>"
            f"{tr('Released under the MIT License.')}<br><br>"
            f"<a href='{updater.RELEASES_PAGE}'>github.com/{updater.REPO}</a>",
        )

    # -- updates -------------------------------------------------------------

    def check_for_updates(self, release: updater.Release | None = None) -> None:
        """Help → Check for Updates, or the Update button (release already known)."""
        dialog = UpdateDialog(self, release)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.quitRequested.connect(self.quit_app)
        dialog.open()

    def show_update_available(self, release: updater.Release) -> None:
        """A newer FIDM is on GitHub: offer it at the top of the window."""
        self._available_release = release
        self.update_button.setText(tr("Update to {version}", version=release.version))
        self.update_button.setToolTip(tr("FIDM {version} is available on GitHub.", version=release.name))
        self.update_button.show()
        tray = getattr(self, "_tray", None)
        if tray is not None and not self.isVisible():
            tray.tell_update(release.version)

    def _update_actions(self, *args) -> None:
        on_list = self.stack.currentWidget() is self.downloads
        selected = self.downloads.selected_items() if on_list else []
        statuses = {item.status for item in selected}
        self.resume_button.setEnabled(bool(statuses & {S.PAUSED, S.FAILED}))
        self.stop_button.setEnabled(bool(statuses & {S.QUEUED, S.DOWNLOADING}))
        self.delete_button.setEnabled(bool(selected))
        everything = {item.status for item in self._manager.items()}
        self.stop_all_button.setEnabled(bool(everything & {S.QUEUED, S.DOWNLOADING}))

    def _on_manager_changed(self) -> None:
        items = self._manager.items()
        self.nav.set_badge("unfinished", sum(1 for i in items if i.status is not S.COMPLETED))
        self._update_actions()

    def _tick(self) -> None:
        self.model.refresh_live_columns()
        self.downloads.update_speed()

    def _refresh_disk(self) -> None:
        self.disk.refresh(Path(self._config.config.download_dir))

    # -- drag and drop -----------------------------------------------------

    def dragEnterEvent(self, event) -> None:
        mime = event.mimeData()
        if mime.hasUrls() or mime.hasText():
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        mime = event.mimeData()
        url = ""
        if mime.hasUrls():
            for candidate in mime.urls():
                if candidate.scheme() in ("http", "https"):
                    url = candidate.toString()
                    break
        if not url and mime.hasText() and mime.text().strip():
            url = mime.text().strip().splitlines()[0]
        event.acceptProposedAction()
        QTimer.singleShot(0, lambda: self.add_url(url))

    # -- window state ------------------------------------------------------

    def _restore_state(self) -> None:
        cfg = self._config.config
        if cfg.window_geometry:
            self.restoreGeometry(QByteArray.fromBase64(cfg.window_geometry.encode("ascii")))
        self.show_view(cfg.last_page)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._title_bar_styled:
            apply_dark_title_bar(self, Colors.WINDOW)
            self._title_bar_styled = True

    def closeEvent(self, event) -> None:
        tray = getattr(self, "_tray", None)
        if tray is not None and not getattr(self, "_quitting", False) and self._config.config.close_to_tray:
            geometry = bytes(self.saveGeometry().toBase64()).decode("ascii")
            self._config.update(window_geometry=geometry, last_page=self._current_page)
            event.ignore()
            self.hide()
            tray.tell_still_running()
            return
        geometry = bytes(self.saveGeometry().toBase64()).decode("ascii")
        self._config.update(window_geometry=geometry, last_page=self._current_page)
        self._live_timer.stop()
        self._disk_timer.stop()
        super().closeEvent(event)
