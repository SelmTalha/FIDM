"""Disk-space card for the drive that holds the download folder."""

from __future__ import annotations

import shutil
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QConicalGradient, QFont, QPainter, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from desktop.i18n import tr, tr_message
from desktop.ui.formatting import human_size
from desktop.ui.icons import Glyph, icon_style
from desktop.ui.theme import Colors, neon_glow, soft_shadow, ui_font


def disk_usage(folder: Path) -> tuple[int, int, Path] | None:
    """(total, used, drive root) of the drive ``folder`` is on, or None."""
    path = folder
    while not path.exists():
        if path.parent == path:
            return None
        path = path.parent
    try:
        usage = shutil.disk_usage(path)
    except OSError:
        return None
    return usage.total, usage.used, Path(path.anchor or path)


class Gauge(QWidget):
    """Half-ring gauge from 0 % to 100 %."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._fraction = 0.0
        self.setFixedHeight(92)

    def set_fraction(self, fraction: float) -> None:
        self._fraction = min(max(fraction, 0.0), 1.0)
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        radius = min(self.width() / 2 - 26, 62)
        center = QPointF(self.width() / 2, 12 + radius)
        ring = QRectF(center.x() - radius, center.y() - radius, radius * 2, radius * 2)
        pen = QPen(QColor(Colors.SURFACE_HOVER), 9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawArc(ring, 0, 180 * 16)
        if self._fraction > 0:
            # Conical gradients run counter-clockwise from 180° (left); the
            # upper half of the ring is 0.5 (right end) … 1.0 (left end).
            gradient = QConicalGradient(center, 180)
            gradient.setColorAt(0.0, QColor(Colors.GRADIENT_START))
            gradient.setColorAt(0.5, QColor(Colors.GRADIENT_END))
            gradient.setColorAt(0.75, QColor(Colors.ACCENT))
            gradient.setColorAt(1.0, QColor(Colors.GRADIENT_START))
            pen.setBrush(gradient)
            p.setPen(pen)
            p.drawArc(ring, 180 * 16, int(-180 * 16 * self._fraction))
        p.setPen(QColor(Colors.TEXT_FAINT))
        p.setFont(ui_font(8))
        p.drawText(QRectF(ring.left() - 18, center.y() + 4, 36, 16), Qt.AlignmentFlag.AlignCenter, "0%")
        p.drawText(QRectF(ring.right() - 18, center.y() + 4, 36, 16), Qt.AlignmentFlag.AlignCenter, "100%")
        p.setPen(QColor(Colors.TEXT))
        p.setFont(ui_font(17, QFont.Weight.DemiBold))
        p.drawText(QRectF(center.x() - 60, center.y() - 34, 120, 32), Qt.AlignmentFlag.AlignCenter,
                   f"{self._fraction * 100:.0f}%")


class DiskCard(QFrame):
    openFolderRequested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        soft_shadow(self, alpha=170, blur=34, dy=8)
        self.setObjectName("Panel")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 16)
        layout.setSpacing(6)

        top = QHBoxLayout()
        icon = QLabel(Glyph.DRIVE)
        icon.setStyleSheet(icon_style(16, Colors.TEXT_MUTED))
        title = QLabel(tr("Disk Space"))
        title.setStyleSheet("font-size: 10pt;")
        top.addWidget(icon)
        top.addWidget(title)
        top.addStretch()
        layout.addLayout(top)

        self.gauge = Gauge()
        layout.addWidget(self.gauge)
        self.detail = QLabel("")
        self.detail.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.detail.setObjectName("Muted")
        self.detail.setWordWrap(True)
        layout.addWidget(self.detail)

        self.open_button = QPushButton(tr("Open Download Folder"))
        self.open_button.setObjectName("Gradient")
        neon_glow(self.open_button, alpha=90, blur=24)
        self.open_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_button.clicked.connect(self.openFolderRequested)
        layout.addSpacing(4)
        layout.addWidget(self.open_button)

    def refresh(self, folder: Path) -> None:
        usage = disk_usage(folder)
        if usage is None:
            self.gauge.set_fraction(0)
            self.detail.setText(tr("Drive not available"))
            return
        total, used, root = usage
        self.gauge.set_fraction(used / total if total else 0)
        self.detail.setText(tr("{free} free of {total}", free=human_size(total - used), total=human_size(total)) + f"\n{root}")
