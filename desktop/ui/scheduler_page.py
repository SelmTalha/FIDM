"""Scheduler page: start and stop queues at configured local times."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTime
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from core.downloader.download_manager import DownloadManager
from core.scheduler import QueueSchedule, ScheduleManager
from desktop.bridge import ManagerBridge
from desktop.i18n import tr
from desktop.ui.page import Page

_DAY_NAMES = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def _card(title: str) -> tuple[QFrame, QVBoxLayout]:
    card = QFrame()
    card.setObjectName("Card")
    layout = QVBoxLayout(card)
    layout.setContentsMargins(20, 16, 20, 18)
    layout.setSpacing(12)
    heading = QLabel(title)
    heading.setObjectName("SectionTitle")
    layout.addWidget(heading)
    return card, layout


class SchedulerPage(Page):
    def __init__(self, manager: DownloadManager, scheduler: ScheduleManager, bridge: ManagerBridge) -> None:
        super().__init__(tr("Scheduler"), tr("Start and stop queues automatically at set times."))
        self._manager = manager
        self._scheduler = scheduler

        edit_card, edit_layout = _card(tr("Queue schedule"))
        form = QFormLayout()
        form.setHorizontalSpacing(20)
        form.setVerticalSpacing(12)

        self.queue_combo = QComboBox()
        self.queue_combo.setMinimumWidth(220)
        form.addRow(tr("Queue"), self.queue_combo)

        self.enabled_check = QCheckBox(tr("Enable schedule for this queue"))
        form.addRow("", self.enabled_check)

        self.start_time = QTimeEdit()
        self.start_time.setDisplayFormat("HH:mm")
        self.start_time.setFixedWidth(110)
        form.addRow(tr("Start at"), self.start_time)

        stop_row = QHBoxLayout()
        self.stop_enabled = QCheckBox(tr("Stop at"))
        self.stop_time = QTimeEdit()
        self.stop_time.setDisplayFormat("HH:mm")
        self.stop_time.setFixedWidth(110)
        stop_row.addWidget(self.stop_enabled)
        stop_row.addWidget(self.stop_time)
        stop_row.addStretch()
        stop_holder = QWidget()
        stop_holder.setLayout(stop_row)
        stop_row.setContentsMargins(0, 0, 0, 0)
        form.addRow(tr("Stop time"), stop_holder)

        days_row = QHBoxLayout()
        days_row.setSpacing(12)
        self.day_checks: list[QCheckBox] = []
        for name in _DAY_NAMES:
            cb = QCheckBox(tr(name))
            cb.setChecked(True)
            self.day_checks.append(cb)
            days_row.addWidget(cb)
        days_row.addStretch()
        days_holder = QWidget()
        days_holder.setLayout(days_row)
        days_row.setContentsMargins(0, 0, 0, 0)
        form.addRow(tr("Days"), days_holder)

        edit_layout.addLayout(form)

        actions = QHBoxLayout()
        self.save_button = QPushButton(tr("Save schedule"))
        self.save_button.setObjectName("Primary")
        self.save_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.status_label = QLabel("")
        self.status_label.setObjectName("Muted")
        actions.addWidget(self.save_button)
        actions.addSpacing(10)
        actions.addWidget(self.status_label, 1)
        edit_layout.addLayout(actions)
        self.root.addWidget(edit_card)

        summary_card, summary_layout = _card(tr("Active schedules"))
        self.summary_label = QLabel("")
        self.summary_label.setObjectName("CardHint")
        self.summary_label.setWordWrap(True)
        summary_layout.addWidget(self.summary_label)
        self.root.addWidget(summary_card)
        self.root.addStretch()

        self.queue_combo.currentIndexChanged.connect(self._load_selected)
        self.stop_enabled.toggled.connect(self.stop_time.setEnabled)
        self.save_button.clicked.connect(self._save)
        bridge.queuesChanged.connect(self.refresh)
        self.refresh()

    def on_shown(self) -> None:
        self.refresh()

    def refresh(self) -> None:
        current = self.queue_combo.currentData()
        self.queue_combo.blockSignals(True)
        self.queue_combo.clear()
        for queue in self._manager.queues():
            self.queue_combo.addItem(tr(queue.name), queue.id)
        if current is not None:
            idx = self.queue_combo.findData(current)
            if idx >= 0:
                self.queue_combo.setCurrentIndex(idx)
        self.queue_combo.blockSignals(False)
        self._load_selected()
        self._refresh_summary()

    def _load_selected(self) -> None:
        queue_id = self.queue_combo.currentData()
        if queue_id is None:
            return
        sched = self._scheduler.get(queue_id)
        self.enabled_check.setChecked(sched.enabled)
        self.start_time.setTime(QTime.fromString(sched.start_time, "HH:mm"))
        self.stop_enabled.setChecked(sched.stop_enabled)
        self.stop_time.setEnabled(sched.stop_enabled)
        self.stop_time.setTime(QTime.fromString(sched.stop_time, "HH:mm"))
        for idx, cb in enumerate(self.day_checks):
            cb.setChecked(idx in sched.weekdays)
        self.status_label.setText("")

    def _save(self) -> None:
        queue_id = self.queue_combo.currentData()
        if queue_id is None:
            return
        days = tuple(i for i, cb in enumerate(self.day_checks) if cb.isChecked())
        sched = QueueSchedule(
            queue_id=queue_id,
            enabled=self.enabled_check.isChecked(),
            start_time=self.start_time.time().toString("HH:mm"),
            stop_enabled=self.stop_enabled.isChecked(),
            stop_time=self.stop_time.time().toString("HH:mm"),
            weekdays=days,
        )
        self._scheduler.save(sched)
        self.status_label.setText(tr("Schedule saved."))
        self._refresh_summary()

    def _refresh_summary(self) -> None:
        names = {q.id: tr(q.name) for q in self._manager.queues()}
        lines: list[str] = []
        for sched in self._scheduler.all():
            if not sched.enabled or sched.queue_id not in names:
                continue
            day_str = ", ".join(tr(_DAY_NAMES[d]) for d in sched.weekdays) or tr("None")
            stop_part = f" · {tr('Stop at')} {sched.stop_time}" if sched.stop_enabled else ""
            lines.append(f"• {names[sched.queue_id]}: {tr('Start at')} {sched.start_time}{stop_part} ({day_str})")
        self.summary_label.setText("\n".join(lines) if lines else tr("No active schedules yet."))
