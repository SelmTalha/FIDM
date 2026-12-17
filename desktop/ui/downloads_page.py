"""The download list: one table filtered by the navigation view and search."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QAction, QGuiApplication, QKeySequence
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMenu,
    QMessageBox,
    QStackedWidget,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from core.config import ConfigManager
from core.downloader.download_manager import DownloadManager
from core.models import DownloadItem, DownloadStatus, Priority
from desktop.components.delegates import ROW_HEIGHT, DownloadRowDelegate
from desktop.components.download_table_model import (
    MEDIA_COLUMNS,
    Column,
    DownloadFilterProxy,
    DownloadTableModel,
)
from desktop.ui.formatting import human_speed
from desktop.ui.icons import Glyph, icon_style
from desktop.ui.shell import reveal_in_explorer
from desktop.ui.theme import Colors
from desktop.i18n import tr, tr_message

S = DownloadStatus

_WIDTHS = {
    Column.SELECT: 52, Column.SIZE: 110, Column.STATUS: 200, Column.SPEED: 110,
    Column.ETA: 110, Column.RESOLUTION: 95, Column.FORMAT: 75, Column.VIDEO_CODEC: 100,
    Column.AUDIO_CODEC: 100, Column.ADDED: 120,
}
_VIEW_TITLES = {
    "all": "All Downloads", "video": "Videos", "audio": "Music", "document": "Documents",
    "archive": "Compressed", "program": "Programs", "image": "Images",
    "unfinished": "Unfinished", "finished": "Finished",
}


class _HoverRefresher(QObject):
    """Repaints the viewport on mouse movement so row hover follows the cursor."""

    def eventFilter(self, watched, event) -> bool:
        if event.type() in (QEvent.Type.MouseMove, QEvent.Type.Leave):
            watched.update()
        return False


class DownloadsView(QWidget):
    def __init__(self, manager: DownloadManager, config: ConfigManager,
                 model: DownloadTableModel) -> None:
        super().__init__()
        self._manager = manager
        self._config = config
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.proxy = DownloadFilterProxy(self)
        self.proxy.setSourceModel(model)

        self.table = QTableView()
        self.table.setObjectName("DownloadTable")
        self.table.setModel(self.proxy)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setShowGrid(False)
        self.table.setWordWrap(False)
        self.table.setSortingEnabled(True)
        self.table.setMouseTracking(True)
        self.table.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(ROW_HEIGHT)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.table.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.table.setItemDelegate(DownloadRowDelegate(self.table))
        header = self.table.horizontalHeader()
        header.setHighlightSections(False)
        header.setSortIndicatorShown(True)
        header.setStretchLastSection(False)
        header.setMinimumSectionSize(40)
        header.setFixedHeight(46)
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        for column, width in _WIDTHS.items():
            self.table.setColumnWidth(column, width)
        header.setSectionResizeMode(Column.SELECT, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(Column.NAME, QHeaderView.ResizeMode.Stretch)
        self.table.sortByColumn(-1, Qt.SortOrder.AscendingOrder)
        self._hover = _HoverRefresher(self)
        self.table.viewport().installEventFilter(self._hover)

        empty = QWidget()
        empty_layout = QVBoxLayout(empty)
        icon = QLabel(Glyph.DOWNLOAD)
        icon.setStyleSheet(icon_style(44, Colors.TEXT_FAINT))
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label = QLabel("")
        self.empty_label.setObjectName("Muted")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setWordWrap(True)
        empty_layout.addStretch()
        empty_layout.addWidget(icon)
        empty_layout.addSpacing(8)
        empty_layout.addWidget(self.empty_label)
        empty_layout.addStretch()

        self.stack = QStackedWidget()
        self.stack.addWidget(self.table)
        self.stack.addWidget(empty)
        body = QHBoxLayout()
        body.setContentsMargins(14, 4, 14, 0)
        body.addWidget(self.stack)
        layout.addLayout(body, 1)

        rule = QFrame()
        rule.setObjectName("HorizontalRule")
        rule.setFixedHeight(1)
        layout.addWidget(rule)

        footer = QHBoxLayout()
        footer.setContentsMargins(30, 12, 24, 14)
        self.select_all = QCheckBox(tr("Select All"))
        self.select_all.setStyleSheet("font-size: 10pt;")
        self.select_all.setTristate(False)
        speed_icon = QLabel(Glyph.SPEED)
        speed_icon.setStyleSheet(icon_style(20, Colors.GRADIENT_START))
        self.speed_label = QLabel("")
        self.speed_label.setStyleSheet("font-size: 10pt; color: #c3cfc6;")
        footer.addWidget(self.select_all)
        footer.addStretch()
        footer.addWidget(speed_icon)
        footer.addSpacing(6)
        footer.addWidget(self.speed_label)
        layout.addLayout(footer)

        # wiring
        self.select_all.clicked.connect(self._on_select_all)
        self.table.selectionModel().selectionChanged.connect(self._sync_select_all)
        self.table.customContextMenuRequested.connect(self._show_context_menu)
        self.table.doubleClicked.connect(self._on_double_click)
        for signal in (self.proxy.rowsInserted, self.proxy.rowsRemoved, self.proxy.modelReset,
                       self.proxy.layoutChanged):
            signal.connect(self._update_empty_state)
        delete_action = QAction(self)
        delete_action.setShortcut(QKeySequence.StandardKey.Delete)
        delete_action.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        delete_action.triggered.connect(self.delete_selected)
        self.table.addAction(delete_action)
        select_action = QAction(self)
        select_action.setShortcut(QKeySequence.StandardKey.SelectAll)
        select_action.setShortcutContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        select_action.triggered.connect(self.table.selectAll)
        self.table.addAction(select_action)

        self.set_view("all")

    # -- view --------------------------------------------------------------

    def set_view(self, view: str) -> None:
        self.table.clearSelection()
        self.proxy.set_view(view)
        for column in MEDIA_COLUMNS:
            self.table.setColumnHidden(column, view != "video")
        self._update_empty_state()

    @property
    def view_title(self) -> str:
        return tr(_VIEW_TITLES.get(self.proxy.view, "Downloads"))

    def set_search(self, text: str) -> None:
        self.proxy.set_search(text)
        self._update_empty_state()

    def _update_empty_state(self, *args) -> None:
        has_rows = self.proxy.rowCount() > 0
        self.stack.setCurrentIndex(0 if has_rows else 1)
        if not has_rows:
            if self.proxy.sourceModel().rowCount() == 0:
                self.empty_label.setText(tr("No downloads yet.\nPaste a link into “Add Url”, press Ctrl+N, "
                                            "or drop a link onto this window."))
            else:
                self.empty_label.setText(tr("Nothing in {view} matches.", view=self.view_title))
        self._sync_select_all()

    def update_speed(self) -> None:
        stats = self._manager.stats()
        parts = [f"{human_speed(stats.current_speed) if stats.current_speed else '0 B/s'}"]
        parts.append(tr("{count} active", count=stats.active_downloads))
        if stats.active_connections:
            parts.append(tr("{count} connections", count=stats.active_connections))
        self.speed_label.setText("   ·   ".join(parts))

    # -- selection ---------------------------------------------------------

    def selected_items(self) -> list[DownloadItem]:
        rows = sorted({index.row() for index in self.table.selectionModel().selectedRows()})
        return [self.proxy.item_at(row) for row in rows]

    def all_items(self) -> list[DownloadItem]:
        return [self.proxy.item_at(row) for row in range(self.proxy.rowCount())]

    def _on_select_all(self, checked: bool) -> None:
        if checked:
            self.table.selectAll()
        else:
            self.table.clearSelection()

    def _sync_select_all(self, *args) -> None:
        rows = self.proxy.rowCount()
        selected = len(self.table.selectionModel().selectedRows()) if rows else 0
        self.select_all.blockSignals(True)
        self.select_all.setChecked(rows > 0 and selected == rows)
        self.select_all.blockSignals(False)
        self.select_all.setEnabled(rows > 0)

    # -- actions -----------------------------------------------------------

    def resume_selected(self) -> None:
        ids = [i.id for i in self.selected_items()]
        self._manager.resume(ids)
        self._manager.retry(ids)

    def stop_selected(self) -> None:
        self._manager.pause([i.id for i in self.selected_items()])

    def delete_selected(self) -> None:
        self.delete_items([i.id for i in self.selected_items()])

    def delete_items(self, ids: list[int]) -> None:
        if not ids:
            return
        if self._config.config.confirm_delete:
            answer = QMessageBox.question(
                self, tr("Delete downloads"),
                tr("Remove {count} download(s) from the list?\n\n"
                   "Completed files stay on disk. Partly downloaded data is deleted.", count=len(ids)),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        self._manager.remove(ids)

    def open_folder(self, item: DownloadItem) -> None:
        if not reveal_in_explorer(item.target_path):
            QMessageBox.information(
                self, tr("Folder not created yet"),
                tr("The folder does not exist yet:\n{folder}\n\nIt is created when the download starts.",
                   folder=item.save_dir),
            )

    def _on_double_click(self, index) -> None:
        if index.column() == Column.SELECT:
            return
        self.open_folder(self.proxy.item_at(index.row()))

    def _show_context_menu(self, pos) -> None:
        selected = self.selected_items()
        if not selected:
            return
        ids = [item.id for item in selected]
        statuses = {item.status for item in selected}
        menu = QMenu(self)
        menu.addAction(tr("Resume"), lambda: self._manager.resume(ids)).setEnabled(S.PAUSED in statuses)
        menu.addAction(tr("Stop"), lambda: self._manager.pause(ids)).setEnabled(
            bool(statuses & {S.QUEUED, S.DOWNLOADING}))
        menu.addAction(tr("Retry"), lambda: self._manager.retry(ids)).setEnabled(S.FAILED in statuses)
        menu.addSeparator()
        priority_menu = menu.addMenu(tr("Priority"))
        for priority in (Priority.HIGH, Priority.NORMAL, Priority.LOW):
            action = priority_menu.addAction(tr(priority.label),
                                             lambda p=priority: self._manager.set_priority(ids, p))
            action.setCheckable(True)
            action.setChecked(all(item.priority == priority for item in selected))
        queue_menu = menu.addMenu(tr("Move to queue"))
        for queue in self._manager.queues():
            action = queue_menu.addAction(tr(queue.name),
                                          lambda q=queue.id: self._manager.move_to_queue(ids, q))
            action.setCheckable(True)
            action.setChecked(all(item.queue_id == queue.id for item in selected))
        menu.addSeparator()
        if len(selected) == 1:
            item = selected[0]
            menu.addAction(tr("Show in folder"), lambda: self.open_folder(item))
            menu.addAction(tr("Copy URL"), lambda: QGuiApplication.clipboard().setText(item.url))
            if item.status is S.FAILED and item.error:
                menu.addAction(tr("Show error"), lambda: QMessageBox.warning(self, item.file_name, tr_message(item.error)))
        menu.addAction(tr("Delete"), lambda: self.delete_items(ids))
        menu.exec(self.table.viewport().mapToGlobal(pos))
