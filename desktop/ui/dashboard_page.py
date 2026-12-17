"""Dashboard: live counters, transfer activity and recent history."""

from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QTreeWidget, QTreeWidgetItem, QVBoxLayout

from core.downloader.download_manager import DownloadManager
from core.storage.history import HistoryEvent
from desktop.bridge import ManagerBridge
from desktop.components.activity_chart import ActivityChart
from desktop.components.stat_card import StatCard
from desktop.ui.formatting import DASH, human_size, human_speed, relative_time
from desktop.ui.icons import Glyph
from desktop.ui.page import Page
from desktop.ui.theme import Colors
from desktop.i18n import tr, tr_message

_EVENT_COLORS = {
    HistoryEvent.COMPLETED: Colors.SUCCESS,
    HistoryEvent.FAILED: Colors.DANGER,
    HistoryEvent.PAUSED: Colors.WARNING,
    HistoryEvent.REMOVED: Colors.TEXT_FAINT,
}


class DashboardPage(Page):
    def __init__(self, manager: DownloadManager, bridge: ManagerBridge) -> None:
        super().__init__(tr("Dashboard"), tr("Overview of your downloads and transfer activity."))
        self._manager = manager

        grid = QGridLayout()
        grid.setSpacing(12)
        self.cards = {
            "active": StatCard(tr("Active downloads"), Glyph.DOWNLOAD, Colors.ACCENT),
            "speed": StatCard(tr("Download speed"), Glyph.SPEED, Colors.INFO),
            "average": StatCard(tr("Average speed"), Glyph.CLOCK, Colors.INFO),
            "total": StatCard(tr("Total downloaded"), Glyph.DATA, Colors.ACCENT_HOVER),
            "completed": StatCard(tr("Completed"), Glyph.CHECK, Colors.SUCCESS),
            "failed": StatCard(tr("Failed"), Glyph.ERROR, Colors.DANGER),
            "queued": StatCard(tr("Waiting"), Glyph.QUEUE, Colors.WARNING),
            "connections": StatCard(tr("Active connections"), Glyph.LINK, Colors.TEXT_MUTED),
        }
        for position, card in enumerate(self.cards.values()):
            grid.addWidget(card, position // 4, position % 4)
        self.root.addLayout(grid)

        lower = QHBoxLayout()
        lower.setSpacing(12)

        chart_card = QFrame()
        chart_card.setObjectName("Card")
        chart_layout = QVBoxLayout(chart_card)
        chart_layout.setContentsMargins(16, 14, 16, 12)
        chart_title = QLabel(tr("Download activity"))
        chart_title.setObjectName("SectionTitle")
        chart_hint = QLabel(tr("Data received per day, last 14 days"))
        chart_hint.setObjectName("CardHint")
        self.chart = ActivityChart()
        chart_layout.addWidget(chart_title)
        chart_layout.addWidget(chart_hint)
        chart_layout.addWidget(self.chart, 1)
        lower.addWidget(chart_card, 3)

        history_card = QFrame()
        history_card.setObjectName("Card")
        history_layout = QVBoxLayout(history_card)
        history_layout.setContentsMargins(16, 14, 16, 12)
        history_title = QLabel(tr("Download history"))
        history_title.setObjectName("SectionTitle")
        self.history = QTreeWidget()
        self.history.setHeaderLabels([tr("Event"), tr("File"), tr("When")])
        self.history.setRootIsDecorated(False)
        self.history.setUniformRowHeights(True)
        self.history.setColumnWidth(0, 90)
        self.history.setColumnWidth(1, 200)
        self.history.setStyleSheet("QTreeWidget { border: none; background: transparent; }")
        self.history_empty = QLabel(tr("Nothing has happened yet. Added downloads appear here."))
        self.history_empty.setObjectName("Muted")
        self.history_empty.setWordWrap(True)
        history_layout.addWidget(history_title)
        history_layout.addWidget(self.history, 1)
        history_layout.addWidget(self.history_empty)
        lower.addWidget(history_card, 2)

        self.root.addLayout(lower, 1)

        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self.refresh_stats)
        self._timer.start()

        self._activity_pending = False
        bridge.changed.connect(self._schedule_activity_refresh)

        self.refresh_stats()
        self.refresh_activity()

    def on_shown(self) -> None:
        self.refresh_stats()
        self.refresh_activity()

    def refresh_stats(self) -> None:
        if not self.isVisible():
            return
        stats = self._manager.stats()
        engine = self._manager.engine_available
        self.cards["active"].set_value(str(stats.active_downloads), tr("running now"))
        self.cards["speed"].set_value(
            human_speed(stats.current_speed) if engine else DASH,
            tr("all running downloads") if engine else tr("available with the download engine"),
        )
        self.cards["average"].set_value(
            human_speed(stats.average_speed) if stats.average_speed else DASH,
            tr("over all recorded transfers"),
        )
        self.cards["total"].set_value(human_size(stats.total_downloaded), tr("all time"))
        self.cards["completed"].set_value(str(stats.completed), tr("in the list"))
        self.cards["failed"].set_value(str(stats.failed), tr("in the list"))
        self.cards["queued"].set_value(str(stats.queued + stats.paused),
                                       tr("{queued} queued · {paused} paused", queued=stats.queued, paused=stats.paused))
        self.cards["connections"].set_value(str(stats.active_connections), tr("open to servers"))

    def _schedule_activity_refresh(self) -> None:
        # Coalesce bursts of events (e.g. "pause all") into one refresh.
        if not self._activity_pending:
            self._activity_pending = True
            QTimer.singleShot(250, self.refresh_activity)

    def refresh_activity(self) -> None:
        self._activity_pending = False
        self.chart.set_data(self._manager.daily_activity(14))
        entries = self._manager.recent_history(60)
        self.history.clear()
        for entry in entries:
            row = QTreeWidgetItem([tr(entry.event.label), entry.file_name, relative_time(entry.created_at)])
            row.setToolTip(1, entry.file_name + (f"\n{tr_message(entry.detail)}" if entry.detail else ""))
            color = _EVENT_COLORS.get(entry.event)
            if color:
                row.setForeground(0, QColor(color))
            self.history.addTopLevelItem(row)
        self.history.setVisible(bool(entries))
        self.history_empty.setVisible(not entries)
        self.refresh_stats()
