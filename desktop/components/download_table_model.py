"""Qt table model over the DownloadManager's items, plus a filter proxy."""

from __future__ import annotations

from datetime import date, datetime
from enum import IntEnum

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QPersistentModelIndex, QSortFilterProxyModel, Qt
from PySide6.QtGui import QColor

from core.downloader.download_manager import DownloadManager
from core.models import Category, DownloadItem, DownloadStatus
from desktop.i18n import tr, tr_message
from desktop.bridge import ManagerBridge
from desktop.ui.formatting import DASH, human_duration, human_size, human_speed
from desktop.ui.theme import Colors


class Column(IntEnum):
    SELECT = 0
    NAME = 1  # file name with its category underneath
    SIZE = 2
    STATUS = 3  # status, progress bar and downloaded amount
    SPEED = 4
    ETA = 5
    RESOLUTION = 6
    FORMAT = 7
    VIDEO_CODEC = 8
    AUDIO_CODEC = 9
    ADDED = 10


HEADERS = {
    Column.SELECT: "",
    Column.NAME: "Name",
    Column.SIZE: "Size",
    Column.STATUS: "Status",
    Column.SPEED: "Speed",
    Column.ETA: "Time Left",
    Column.RESOLUTION: "Resolution",
    Column.FORMAT: "Format",
    Column.VIDEO_CODEC: "Video Codec",
    Column.AUDIO_CODEC: "Audio Codec",
    Column.ADDED: "Added",
}
MEDIA_COLUMNS = (Column.RESOLUTION, Column.FORMAT, Column.VIDEO_CODEC, Column.AUDIO_CODEC)
ITEM_ROLE = Qt.ItemDataRole.UserRole + 1
SORT_ROLE = Qt.ItemDataRole.UserRole + 2
_LEFT = int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)


def format_added(timestamp: float) -> str:
    when = datetime.fromtimestamp(timestamp)
    if when.date() == date.today():
        return tr("Today {time}", time=f"{when:%H:%M}")
    return f"{when:%Y/%m/%d}"


class DownloadTableModel(QAbstractTableModel):
    def __init__(self, manager: DownloadManager, bridge: ManagerBridge, parent=None) -> None:
        super().__init__(parent)
        self._manager = manager
        self._items: list[DownloadItem] = manager.items()
        self._rows: dict[int, int] = {}
        self._reindex()
        bridge.itemAdded.connect(self._on_added)
        bridge.itemUpdated.connect(self._on_updated)
        bridge.itemRemoved.connect(self._on_removed)

    def item_at(self, row: int) -> DownloadItem:
        return self._items[row]

    def live_stats(self, item: DownloadItem):
        if item.status is DownloadStatus.DOWNLOADING:
            return self._manager.transfer_stats(item.id)
        return None

    def refresh_live_columns(self) -> None:
        """Repaint status / speed / time-left of running downloads."""
        for row, item in enumerate(self._items):
            if item.status is DownloadStatus.DOWNLOADING:
                self.dataChanged.emit(self.index(row, Column.STATUS), self.index(row, Column.ETA))

    # -- Qt model interface ------------------------------------------------

    def rowCount(self, parent: QModelIndex | QPersistentModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._items)

    def columnCount(self, parent: QModelIndex | QPersistentModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(Column)

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole):
        if orientation == Qt.Orientation.Horizontal:
            if role == Qt.ItemDataRole.DisplayRole:
                return tr(HEADERS[Column(section)])
            if role == Qt.ItemDataRole.TextAlignmentRole:
                return _LEFT
        return None

    def data(self, index: QModelIndex | QPersistentModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        item = self._items[index.row()]
        column = Column(index.column())
        if role == ITEM_ROLE:
            return item
        if role == Qt.ItemDataRole.DisplayRole:
            return self._display(item, column)
        if role == SORT_ROLE:
            return self._sort_key(item, column)
        if role == Qt.ItemDataRole.ToolTipRole:
            return self._tooltip(item, column)
        if role == Qt.ItemDataRole.ForegroundRole and column != Column.NAME:
            return QColor(Colors.TEXT_SOFT)
        if role == Qt.ItemDataRole.TextAlignmentRole:
            return _LEFT
        return None

    # -- helpers -----------------------------------------------------------

    def _display(self, item: DownloadItem, column: Column) -> str:
        live = self.live_stats(item)
        if column == Column.NAME:
            return item.file_name
        if column == Column.SIZE:
            return human_size(item.total_size)
        if column == Column.STATUS:
            return tr(item.status.label)
        if column == Column.SPEED:
            return human_speed(live.speed) if live else DASH
        if column == Column.ETA:
            if item.status is DownloadStatus.COMPLETED:
                return tr("Done")
            return human_duration(live.eta_seconds) if live and live.eta_seconds is not None else DASH
        if column == Column.ADDED:
            return format_added(item.created_at)
        if column == Column.RESOLUTION:
            return item.resolution or DASH
        if column == Column.FORMAT:
            return item.media_format or DASH
        if column == Column.VIDEO_CODEC:
            return item.video_codec or DASH
        if column == Column.AUDIO_CODEC:
            return item.audio_codec or DASH
        return ""

    @staticmethod
    def _sort_key(item: DownloadItem, column: Column):
        if column == Column.NAME:
            return item.file_name.casefold()
        if column == Column.SIZE:
            return item.total_size if item.total_size is not None else -1
        if column == Column.STATUS:
            return (item.status.value, item.progress if item.progress is not None else -1.0)
        if column in MEDIA_COLUMNS:
            return {Column.RESOLUTION: item.resolution, Column.FORMAT: item.media_format,
                    Column.VIDEO_CODEC: item.video_codec, Column.AUDIO_CODEC: item.audio_codec}[column] or ""
        return item.created_at

    def _tooltip(self, item: DownloadItem, column: Column) -> str | None:
        if column == Column.NAME:
            return f"{item.file_name}\n{item.url}\n{tr('Save to')}: {item.target_path}"
        if column == Column.STATUS and item.status is DownloadStatus.FAILED and item.error:
            return tr_message(item.error)
        return None

    def _reindex(self) -> None:
        self._rows = {item.id: row for row, item in enumerate(self._items)}

    def _on_added(self, item: DownloadItem) -> None:
        if item.id in self._rows:
            self._on_updated(item)
            return
        row = len(self._items)
        self.beginInsertRows(QModelIndex(), row, row)
        self._items.append(item)
        self._rows[item.id] = row
        self.endInsertRows()

    def _on_updated(self, item: DownloadItem) -> None:
        row = self._rows.get(item.id)
        if row is None:
            self._on_added(item)
            return
        self._items[row] = item
        self.dataChanged.emit(self.index(row, 0), self.index(row, len(Column) - 1))

    def _on_removed(self, item: DownloadItem) -> None:
        row = self._rows.get(item.id)
        if row is None:
            return
        self.beginRemoveRows(QModelIndex(), row, row)
        del self._items[row]
        self._reindex()
        self.endRemoveRows()


# Views selectable in the navigation panel.
VIEW_CATEGORIES: dict[str, set[Category] | None] = {
    "all": None,
    "video": {Category.VIDEO},
    "audio": {Category.AUDIO},
    "document": {Category.DOCUMENT},
    "archive": {Category.ARCHIVE},
    "program": {Category.PROGRAM},
    "image": {Category.IMAGE},
    "unfinished": None,
    "finished": None,
}


def view_accepts(view: str, item: DownloadItem) -> bool:
    if view == "unfinished":
        return item.status is not DownloadStatus.COMPLETED
    if view == "finished":
        return item.status is DownloadStatus.COMPLETED
    categories = VIEW_CATEGORIES.get(view)
    return categories is None or item.category in categories


class DownloadFilterProxy(QSortFilterProxyModel):
    """Shows the rows of one navigation view that match the search text."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._view = "all"
        self._search = ""
        self.setSortRole(SORT_ROLE)
        self.setDynamicSortFilter(True)

    @property
    def view(self) -> str:
        return self._view

    def _change(self, apply) -> None:
        if hasattr(self, "beginFilterChange"):  # Qt >= 6.9
            self.beginFilterChange()
            apply()
            self.endFilterChange(QSortFilterProxyModel.Direction.Rows)
        else:
            apply()
            self.invalidateFilter()

    def set_view(self, view: str) -> None:
        self._change(lambda: setattr(self, "_view", view))

    def set_search(self, text: str) -> None:
        self._change(lambda: setattr(self, "_search", text.strip().casefold()))

    def filterAcceptsRow(self, source_row: int, source_parent: QModelIndex | QPersistentModelIndex) -> bool:
        item: DownloadItem = self.sourceModel().item_at(source_row)
        if not view_accepts(self._view, item):
            return False
        if self._search:
            return self._search in item.file_name.casefold() or self._search in item.url.casefold()
        return True

    def item_at(self, proxy_row: int) -> DownloadItem:
        source_index = self.mapToSource(self.index(proxy_row, 0))
        return self.sourceModel().item_at(source_index.row())
