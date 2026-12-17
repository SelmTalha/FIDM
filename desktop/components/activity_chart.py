"""Bar chart of bytes downloaded per day."""

from __future__ import annotations

import math
from datetime import date

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QToolTip, QWidget

from desktop.i18n import long_date, short_date, tr
from desktop.ui.formatting import human_size
from desktop.ui.theme import Colors, ui_font


def nice_ceiling(value: float) -> float:
    """Smallest 'round' number of bytes >= value, for 4 even axis steps.

    Rounding happens in the unit the axis displays (B, KB, MB, ... in 1024s),
    so the labels read e.g. 0 / 100 / 200 / 300 / 400 MB.
    """
    if value <= 0:
        return 1.0
    unit = 1.0
    while value / unit >= 1024 and unit < 1024 ** 4:
        unit *= 1024
    scaled = value / unit
    exponent = 10 ** math.floor(math.log10(scaled))
    for factor in (1, 2, 4, 6, 8, 10):
        if factor * exponent >= scaled:
            return factor * exponent * unit
    return 10 * exponent * unit


class ActivityChart(QWidget):
    LEFT = 64
    BOTTOM = 26
    TOP = 10
    RIGHT = 8
    GRID_LINES = 4

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._data: list[tuple[date, int]] = []
        self._bars: list[QRectF] = []
        self.setMinimumHeight(190)
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_data(self, data: list[tuple[date, int]]) -> None:
        self._data = list(data)
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        plot = QRectF(self.LEFT, self.TOP, self.width() - self.LEFT - self.RIGHT,
                      self.height() - self.TOP - self.BOTTOM)
        peak = max((v for _, v in self._data), default=0)
        ceiling = nice_ceiling(peak)

        p.setFont(ui_font(8))
        for i in range(self.GRID_LINES + 1):
            y = plot.bottom() - plot.height() * i / self.GRID_LINES
            p.setPen(QPen(QColor(Colors.BORDER), 1))
            p.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
            p.setPen(QColor(Colors.TEXT_FAINT))
            label = human_size(ceiling * i / self.GRID_LINES) if peak else ("0 B" if i == 0 else "")
            p.drawText(QRectF(0, y - 8, self.LEFT - 10, 16),
                       Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, label)

        self._bars = []
        if not self._data:
            return
        slot = plot.width() / len(self._data)
        bar_width = max(min(slot * 0.56, 30), 3)
        today = date.today()
        for index, (day, value) in enumerate(self._data):
            x = plot.left() + slot * index + (slot - bar_width) / 2
            height = plot.height() * (value / ceiling) if peak else 0
            bar = QRectF(x, plot.bottom() - height, bar_width, height)
            self._bars.append(QRectF(plot.left() + slot * index, plot.top(), slot, plot.height()))
            if value > 0:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(Colors.ACCENT if day == today else "#1d5a35"))
                p.drawRoundedRect(bar, min(3, height / 2), min(3, height / 2))
            if index % 2 == (len(self._data) - 1) % 2:
                p.setPen(QColor(Colors.TEXT if day == today else Colors.TEXT_FAINT))
                p.drawText(QRectF(plot.left() + slot * index - 10, plot.bottom() + 4, slot + 20, 18),
                           Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
                           tr("Today") if day == today else short_date(day))

        if not peak:
            p.setFont(ui_font(9))
            p.setPen(QColor(Colors.TEXT_MUTED))
            p.drawText(plot, Qt.AlignmentFlag.AlignCenter,
                       tr("No data transferred in this period yet"))

    def mouseMoveEvent(self, event) -> None:
        pos = event.position()
        for index, area in enumerate(self._bars):
            if area.contains(pos):
                day, value = self._data[index]
                QToolTip.showText(event.globalPosition().toPoint(),
                                  long_date(day) + "\n" + tr("{size} downloaded", size=human_size(value)), self)
                return
        QToolTip.hideText()
