"""Main toolbar: the Add URL bar and icon buttons with labels underneath."""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter
from PySide6.QtWidgets import (
    QAbstractButton,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QSizePolicy,
    QToolButton,
    QWidget,
)

from desktop.i18n import tr, tr_message
from desktop.ui.icons import Glyph, glyph_icon, icon_font, icon_style
from desktop.ui.theme import Colors, neon_glow


class RoundGradientButton(QAbstractButton):
    """The neon-green download button at the end of the Add URL bar."""

    def __init__(self, glyph: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._glyph = glyph
        self.setFixedSize(44, 44)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        neon_glow(self, alpha=120, blur=22)

    def enterEvent(self, event) -> None:
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        gradient = QLinearGradient(r.topLeft(), r.bottomRight())
        gradient.setColorAt(0, QColor("#b8ff6a" if self.underMouse() else Colors.GRADIENT_END))
        gradient.setColorAt(1, QColor(Colors.GRADIENT_START))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(gradient)
        p.drawRoundedRect(r, 12, 12)
        p.setPen(QColor(Colors.ON_ACCENT))
        p.setFont(icon_font(18))
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, self._glyph)


class AddUrlBar(QFrame):
    """Paste a link and press Enter (or the button) to add it."""

    submitted = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("AddUrlBar")
        self.setFixedHeight(56)
        self.setMinimumWidth(270)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 6, 6, 6)
        layout.setSpacing(10)
        icon = QLabel(Glyph.LINK)
        icon.setStyleSheet(icon_style(18, "#aab8ae"))
        self.edit = QLineEdit()
        self.edit.setPlaceholderText(tr("Add Url"))
        self.button = RoundGradientButton(Glyph.DOWNLOAD)
        self.button.setToolTip(tr("Add this link (Enter)"))
        layout.addWidget(icon)
        layout.addWidget(self.edit, 1)
        layout.addWidget(self.button)
        self.edit.returnPressed.connect(self._submit)
        self.button.clicked.connect(self._submit)

    def _submit(self) -> None:
        self.submitted.emit(self.edit.text().strip())
        self.edit.clear()


def toolbar_button(text: str, glyph: str, tooltip: str = "", checkable: bool = False) -> QToolButton:
    button = QToolButton()
    button.setObjectName("ToolbarButton")
    button.setText(text)
    button.setIcon(glyph_icon(glyph, "#d4e0d7", Colors.TEXT_FAINT, 24))
    button.setIconSize(QSize(24, 24))
    button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setMinimumWidth(72)
    button.setFixedHeight(62)
    button.setCheckable(checkable)
    button.setToolTip(tooltip or text)
    button.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
    return button


def toolbar_separator() -> QFrame:
    line = QFrame()
    line.setObjectName("ToolbarSeparator")
    line.setFixedSize(1, 36)
    return line
