"""Dashboard statistic card."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from desktop.ui.icons import icon_style


class StatCard(QFrame):
    def __init__(self, title: str, glyph: str, color: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        self.setMinimumHeight(104)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(4)

        top = QHBoxLayout()
        title_label = QLabel(title)
        title_label.setObjectName("CardTitle")
        icon = QLabel(glyph)
        icon.setStyleSheet(icon_style(16, color))
        icon.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        top.addWidget(title_label)
        top.addStretch()
        top.addWidget(icon)
        layout.addLayout(top)

        self._value = QLabel("—")
        self._value.setObjectName("CardValue")
        layout.addWidget(self._value)

        self._hint = QLabel("")
        self._hint.setObjectName("CardHint")
        layout.addWidget(self._hint)
        layout.addStretch()

    def set_value(self, value: str, hint: str | None = None) -> None:
        self._value.setText(value)
        if hint is not None:
            self._hint.setText(hint)
