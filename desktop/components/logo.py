"""The FIDM mark (assets/fidm.svg) with a faint neon glow."""

from __future__ import annotations

from PySide6.QtCore import QRectF
from PySide6.QtGui import QPainter
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QWidget

from desktop.ui.theme import ASSETS, neon_glow


class LogoMark(QWidget):
    def __init__(self, size: int = 30, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(size, size)
        self._renderer = QSvgRenderer(f"{ASSETS}/fidm.svg", self)
        neon_glow(self, alpha=90, blur=18)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._renderer.render(p, QRectF(self.rect()))
