"""Queue management: create, rename, delete queues and set their concurrency."""

from __future__ import annotations

from collections import Counter

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QWidget,
)

from core.downloader.download_manager import DownloadManager
from core.downloader.queue_manager import QUEUE_CONCURRENCY_RANGE, QueueError
from core.models import DownloadStatus
from desktop.bridge import ManagerBridge
from desktop.ui.page import Page
from desktop.i18n import tr, tr_message

S = DownloadStatus
_HEADERS = ["Queue", "Simultaneous downloads", "Waiting", "Running", "Paused", "Completed", "Total"]


class QueuesPage(Page):
    def __init__(self, manager: DownloadManager, bridge: ManagerBridge) -> None:
        super().__init__(
            tr("Queues"),
            tr("Downloads start in priority order (High, Normal, Low; oldest first). "
               "Each queue limits how many of its downloads run at once, within the global limit set in Settings."),
        )
        self._manager = manager

        toolbar = QHBoxLayout()
        self.new_button = QPushButton(tr("New queue"))
        self.new_button.setObjectName("Primary")
        self.rename_button = QPushButton(tr("Rename"))
        self.delete_button = QPushButton(tr("Delete"))
        self.delete_button.setObjectName("Danger")
        for button in (self.new_button, self.rename_button, self.delete_button):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            toolbar.addWidget(button)
        toolbar.addStretch()
        self.root.addLayout(toolbar)

        self.table = QTableWidget(0, len(_HEADERS))
        self.table.setHorizontalHeaderLabels([tr(h) for h in _HEADERS])
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(44)
        self.table.setShowGrid(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        header = self.table.horizontalHeader()
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setHighlightSections(False)
        self.table.setColumnWidth(1, 180)
        for column in range(2, len(_HEADERS)):
            self.table.setColumnWidth(column, 90)
        self.root.addWidget(self.table, 1)

        self.new_button.clicked.connect(self._create)
        self.rename_button.clicked.connect(self._rename)
        self.delete_button.clicked.connect(self._delete)
        self.table.itemSelectionChanged.connect(self._update_buttons)
        # Refresh later rather than inside the signal: the spin box that caused
        # the change must not be replaced while its own signal is running.
        self._refresh_pending = False
        bridge.changed.connect(self._schedule_refresh)
        self.refresh()

    def _schedule_refresh(self) -> None:
        if not self._refresh_pending:
            self._refresh_pending = True
            QTimer.singleShot(0, self.refresh)

    def on_shown(self) -> None:
        self.refresh()

    def _selected_queue_id(self) -> int | None:
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return None
        return self.table.item(rows[0].row(), 0).data(Qt.ItemDataRole.UserRole)

    def _update_buttons(self) -> None:
        queue_id = self._selected_queue_id()
        self.rename_button.setEnabled(queue_id is not None)
        self.delete_button.setEnabled(queue_id is not None and queue_id != self._manager.default_queue_id)

    def refresh(self) -> None:
        self._refresh_pending = False
        selected = self._selected_queue_id()
        counts: dict[int, Counter] = {}
        for item in self._manager.items():
            counts.setdefault(item.queue_id, Counter())[item.status] += 1

        queues = self._manager.queues()
        self.table.setRowCount(len(queues))
        low, high = QUEUE_CONCURRENCY_RANGE
        for row, queue in enumerate(queues):
            c = counts.get(queue.id, Counter())
            name = tr(queue.name) + (tr("  (default)") if queue.id == self._manager.default_queue_id else "")
            name_item = QTableWidgetItem(name)
            name_item.setData(Qt.ItemDataRole.UserRole, queue.id)
            self.table.setItem(row, 0, name_item)

            spin = QSpinBox()
            spin.setRange(low, high)
            spin.setValue(queue.max_concurrent)
            spin.setFixedSize(90, 30)
            spin.setToolTip(tr("How many downloads of this queue may run at the same time"))
            spin.valueChanged.connect(lambda value, qid=queue.id: self._set_concurrency(qid, value))
            holder = QWidget()
            holder_layout = QHBoxLayout(holder)
            holder_layout.setContentsMargins(8, 0, 8, 0)
            holder_layout.addWidget(spin)
            holder_layout.addStretch()
            self.table.setCellWidget(row, 1, holder)

            values = [c[S.QUEUED], c[S.DOWNLOADING], c[S.PAUSED], c[S.COMPLETED], sum(c.values())]
            for offset, value in enumerate(values, start=2):
                cell = QTableWidgetItem(str(value))
                cell.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
                self.table.setItem(row, offset, cell)
            if queue.id == selected:
                self.table.selectRow(row)
        self._update_buttons()

    def _set_concurrency(self, queue_id: int, value: int) -> None:
        try:
            self._manager.set_queue_concurrency(queue_id, value)
        except QueueError as exc:
            QMessageBox.warning(self, tr("Queue"), tr_message(str(exc)))

    def _create(self) -> None:
        name, ok = QInputDialog.getText(self, tr("New queue"), tr("Queue name:"))
        if not ok:
            return
        try:
            self._manager.create_queue(name)
        except QueueError as exc:
            QMessageBox.warning(self, tr("New queue"), tr_message(str(exc)))

    def _rename(self) -> None:
        queue_id = self._selected_queue_id()
        if queue_id is None:
            return
        current = next(q.name for q in self._manager.queues() if q.id == queue_id)
        name, ok = QInputDialog.getText(self, tr("Rename queue"), tr("Queue name:"), text=current)
        if not ok:
            return
        try:
            self._manager.rename_queue(queue_id, name)
        except QueueError as exc:
            QMessageBox.warning(self, tr("Rename queue"), tr_message(str(exc)))

    def _delete(self) -> None:
        queue_id = self._selected_queue_id()
        if queue_id is None:
            return
        answer = QMessageBox.question(
            self, tr("Delete queue"),
            tr("Delete this queue? Its downloads move to the default queue."),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            self._manager.delete_queue(queue_id)
        except QueueError as exc:
            QMessageBox.warning(self, tr("Delete queue"), tr_message(str(exc)))
