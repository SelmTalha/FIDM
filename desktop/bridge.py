"""Bridge from the Qt-free core to Qt signals.

The DownloadManager calls its listeners from whichever thread made the
change (often the download engine's worker thread). Re-emitting them as Qt
signals means slots on GUI objects run on the GUI thread via queued
connections, so widgets are never touched from a worker thread.
"""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal

from core.downloader.download_manager import DownloadManager, ManagerEvent
from core.models import DownloadItem


class ManagerBridge(QObject):
    itemAdded = Signal(object)
    itemUpdated = Signal(object)
    itemRemoved = Signal(object)
    queuesChanged = Signal()
    changed = Signal()  # any of the above; for summaries and counters

    def __init__(self, manager: DownloadManager, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._manager = manager
        manager.add_listener(self._on_event)

    def detach(self) -> None:
        self._manager.remove_listener(self._on_event)

    def _on_event(self, event: ManagerEvent, item: DownloadItem | None) -> None:
        if event is ManagerEvent.ADDED:
            self.itemAdded.emit(item)
        elif event is ManagerEvent.UPDATED:
            self.itemUpdated.emit(item)
        elif event is ManagerEvent.REMOVED:
            self.itemRemoved.emit(item)
        elif event is ManagerEvent.QUEUES_CHANGED:
            self.queuesChanged.emit()
        self.changed.emit()
