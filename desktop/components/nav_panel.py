"""Left navigation panel: download views by category and state."""

from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter
from PySide6.QtWidgets import QAbstractButton, QButtonGroup, QFrame, QVBoxLayout, QWidget

from desktop.i18n import tr, tr_message
from desktop.ui.icons import Glyph, icon_font
from desktop.ui.theme import Colors, soft_shadow, ui_font


class NavItem(QAbstractButton):
    expandToggled = Signal(bool)

    def __init__(self, key: str, glyph: str, text: str, *, child: bool = False,
                 expandable: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.key = key
        self._glyph = glyph
        self._child = child
        self._expandable = expandable
        self._expanded = True
        self._badge: int | None = None
        self.setText(text)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(36 if child else 42)
        self.setAccessibleName(text)

    @property
    def expanded(self) -> bool:
        return self._expanded

    def set_badge(self, count: int | None) -> None:
        count = count or None
        if count != self._badge:
            self._badge = count
            self.update()

    def sizeHint(self) -> QSize:
        return QSize(220, self.height())

    def enterEvent(self, event) -> None:
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self.update()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self._expandable and event.position().x() > self.width() - 40:
            self._expanded = not self._expanded
            self.expandToggled.emit(self._expanded)
            self.update()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(6, 2, -6, -2)
        checked = self.isChecked()
        hovered = self.underMouse()
        if checked or hovered:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(Colors.SURFACE_HOVER if checked else Colors.SURFACE_ALT))
            p.drawRoundedRect(r, 9, 9)
        if checked:
            # neon marker with a faint halo on the left edge of the selected item
            halo = QColor(Colors.ACCENT)
            halo.setAlpha(55)
            p.setBrush(halo)
            p.drawRoundedRect(QRectF(r.left() - 1, r.center().y() - 11, 7, 22), 3.5, 3.5)
            p.setBrush(QColor(Colors.ACCENT))
            p.drawRoundedRect(QRectF(r.left() + 1, r.center().y() - 9, 3, 18), 1.5, 1.5)

        indent = 36 if self._child else 10
        p.setFont(icon_font(14 if self._child else 17))
        p.setPen(QColor(Colors.ACCENT_HOVER if checked else ("#8f9d93" if self._child else "#c3cfc6")))
        p.drawText(QRectF(r.left() + indent, r.top(), 24, r.height()), Qt.AlignmentFlag.AlignCenter, self._glyph)

        weight = QFont.Weight.DemiBold if checked else QFont.Weight.Normal
        p.setFont(ui_font(9.5 if self._child else 10, weight))
        color = Colors.TEXT if checked or hovered else ("#9aa89e" if self._child else "#d4e0d7")
        p.setPen(QColor(color))
        right = r.right() - (40 if self._expandable else 8)
        text_rect = QRectF(r.left() + indent + 34, r.top(), right - (r.left() + indent + 34), r.height())
        p.drawText(text_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self.text())

        if self._badge:
            font = ui_font(8, QFont.Weight.DemiBold)
            p.setFont(font)
            label = str(self._badge) if self._badge < 1000 else "999+"
            width = max(QFontMetrics(font).horizontalAdvance(label) + 12, 22)
            badge = QRectF(right - width, r.center().y() - 9, width, 18)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(Colors.ACCENT_SOFT if checked else Colors.SURFACE_HOVER))
            p.drawRoundedRect(badge, 9, 9)
            p.setPen(QColor(Colors.ACCENT_HOVER if checked else Colors.TEXT_MUTED))
            p.drawText(badge, Qt.AlignmentFlag.AlignCenter, label)

        if self._expandable:
            p.setFont(icon_font(11))
            p.setPen(QColor(Colors.TEXT_MUTED))
            p.drawText(QRectF(r.right() - 34, r.top(), 28, r.height()), Qt.AlignmentFlag.AlignCenter,
                       Glyph.CHEVRON_UP if self._expanded else Glyph.CHEVRON_DOWN)


# key, glyph, label, child-of
NAV_ITEMS: list[tuple[str, str, str, str | None]] = [
    ("dashboard", Glyph.HOME, "Dashboard", None),
    ("all", Glyph.COLLECTION, "All Downloads", None),
    ("audio", Glyph.AUDIO, "Music", "all"),
    ("archive", Glyph.ARCHIVE, "Compressed", "all"),
    ("video", Glyph.VIDEO, "Videos", "all"),
    ("program", Glyph.PROGRAM, "Programs", "all"),
    ("document", Glyph.DOCUMENT, "Documents", "all"),
    ("image", Glyph.IMAGE, "Images", "all"),
    ("unfinished", Glyph.UNFINISHED, "Unfinished", None),
    ("finished", Glyph.FINISHED, "Finished", None),
]


class NavPanel(QFrame):
    """Emits ``viewSelected(key)``; toolbar pages (queues, settings...) deselect it."""

    viewSelected = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Panel")
        soft_shadow(self, alpha=170, blur=34, dy=8)
        self._items: dict[str, NavItem] = {}
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 10, 8, 10)
        layout.setSpacing(2)
        children: dict[str, list[NavItem]] = {}
        for key, glyph, label, parent_key in NAV_ITEMS:
            has_children = any(p == key for *_, p in NAV_ITEMS)
            item = NavItem(key, glyph, tr(label), child=parent_key is not None, expandable=has_children)
            item.clicked.connect(lambda _=False, k=key: self.viewSelected.emit(k))
            self._group.addButton(item)
            self._items[key] = item
            layout.addWidget(item)
            if parent_key:
                children.setdefault(parent_key, []).append(item)
        for parent_key, kids in children.items():
            self._items[parent_key].expandToggled.connect(
                lambda expanded, kids=kids: [k.setVisible(expanded) for k in kids])

    def select(self, key: str | None) -> None:
        """Check the item for ``key``; None (a toolbar page) unchecks all."""
        if key in self._items:
            self._items[key].setChecked(True)
        else:
            self._group.setExclusive(False)
            for item in self._items.values():
                item.setChecked(False)
            self._group.setExclusive(True)

    def set_badge(self, key: str, count: int | None) -> None:
        if key in self._items:
            self._items[key].set_badge(count)
