"""Painting of the download table rows (checkbox, file icon, status bar)."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QItemSelectionModel, QModelIndex, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath
from PySide6.QtWidgets import QStyle, QStyledItemDelegate, QStyleOptionViewItem, QTableView

from core.models import Category, DownloadItem, DownloadStatus
from desktop.i18n import tr, tr_message
from desktop.components.download_table_model import ITEM_ROLE, Column
from desktop.ui.formatting import human_size
from desktop.ui.icons import Glyph, icon_font
from desktop.ui.theme import Colors, ui_font

S = DownloadStatus

CATEGORY_GLYPHS = {
    Category.VIDEO: Glyph.VIDEO,
    Category.AUDIO: Glyph.AUDIO,
    Category.DOCUMENT: Glyph.DOCUMENT,
    Category.ARCHIVE: Glyph.ARCHIVE,
    Category.PROGRAM: Glyph.PROGRAM,
    Category.IMAGE: Glyph.IMAGE,
    Category.OTHER: Glyph.OTHER,
}
CATEGORY_LABELS = {
    Category.AUDIO: "Music",
    Category.ARCHIVE: "Archive",
    Category.PROGRAM: "Program",
}

ROW_HOVER = "#121a15"
ROW_SELECTED = "#16221a"
ROW_HEIGHT = 64


def paint_gradient_bar(p: QPainter, rect: QRectF, fraction: float, dim: bool = False) -> None:
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(Colors.SURFACE_HOVER))
    p.drawRoundedRect(rect, rect.height() / 2, rect.height() / 2)
    if fraction <= 0:
        return
    fill = QRectF(rect)
    fill.setWidth(max(rect.width() * min(fraction, 1.0), rect.height()))
    gradient = QLinearGradient(fill.topLeft(), fill.topRight())
    start, end = QColor(Colors.GRADIENT_START), QColor(Colors.GRADIENT_END)
    if dim:
        start.setAlpha(110)
        end.setAlpha(110)
    gradient.setColorAt(0, start)
    gradient.setColorAt(1, end)
    p.setBrush(gradient)
    p.drawRoundedRect(fill, rect.height() / 2, rect.height() / 2)


class DownloadRowDelegate(QStyledItemDelegate):
    def __init__(self, view: QTableView) -> None:
        super().__init__(view)
        self._view = view

    # -- row background --------------------------------------------------

    def _visible_edges(self) -> tuple[int, int]:
        header = self._view.horizontalHeader()
        visible = [header.logicalIndex(v) for v in range(header.count())
                   if not header.isSectionHidden(header.logicalIndex(v))]
        return visible[0], visible[-1]

    def _paint_background(self, p: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        if not (selected or hovered):
            return
        rect = QRectF(option.rect).adjusted(0, 3, 0, -3)
        first, last = self._visible_edges()
        radius = 12.0
        path = QPainterPath()
        if index.column() in (first, last):
            # Rounded only on the outer ends of the row.
            path.addRoundedRect(rect.adjusted(0 if index.column() == first else -radius, 0,
                                              0 if index.column() == last else radius, 0),
                                radius, radius)
            p.save()
            p.setClipRect(rect)
            p.fillPath(path, QColor(ROW_SELECTED if selected else ROW_HOVER))
            p.restore()
        else:
            p.fillRect(rect, QColor(ROW_SELECTED if selected else ROW_HOVER))

    # -- painting ----------------------------------------------------------

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._paint_background(painter, option, index)
        item: DownloadItem = index.data(ITEM_ROLE)
        column = Column(index.column())
        rect = QRectF(option.rect)
        if column == Column.SELECT:
            self._paint_check(painter, rect, bool(option.state & QStyle.StateFlag.State_Selected))
        elif column == Column.NAME:
            self._paint_name(painter, rect, item)
        elif column == Column.STATUS:
            self._paint_status(painter, rect, item)
        else:
            painter.setFont(ui_font(9.5))
            painter.setPen(QColor(Colors.TEXT_SOFT))
            text = index.data(Qt.ItemDataRole.DisplayRole) or ""
            elided = painter.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, int(rect.width() - 12))
            painter.drawText(rect.adjusted(8, 0, -4, 0),
                             Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, elided)
        painter.restore()

    @staticmethod
    def _check_rect(rect: QRectF) -> QRectF:
        return QRectF(rect.center().x() - 9, rect.center().y() - 9, 18, 18)

    def _paint_check(self, p: QPainter, rect: QRectF, checked: bool) -> None:
        box = self._check_rect(rect)
        if checked:
            gradient = QLinearGradient(box.topLeft(), box.bottomRight())
            gradient.setColorAt(0, QColor(Colors.GRADIENT_START))
            gradient.setColorAt(1, QColor(Colors.GRADIENT_END))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(gradient)
            p.drawRoundedRect(box, 5, 5)
            p.setPen(QColor(Colors.ON_ACCENT))
            p.setFont(icon_font(11))
            p.drawText(box, Qt.AlignmentFlag.AlignCenter, Glyph.CHECK)
        else:
            p.setPen(QColor("#3a4a3f"))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(box.adjusted(0.5, 0.5, -0.5, -0.5), 5, 5)

    def _paint_name(self, p: QPainter, rect: QRectF, item: DownloadItem) -> None:
        tile = QRectF(rect.left() + 4, rect.center().y() - 18, 36, 36)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(Colors.SURFACE_ALT))
        p.drawRoundedRect(tile, 10, 10)
        p.setFont(icon_font(17))
        p.setPen(QColor("#d4e0d7"))
        p.drawText(tile, Qt.AlignmentFlag.AlignCenter, CATEGORY_GLYPHS[item.category])

        text_left = tile.right() + 14
        width = rect.right() - text_left - 8
        p.setFont(ui_font(10.5))
        p.setPen(QColor(Colors.TEXT))
        name = p.fontMetrics().elidedText(item.file_name, Qt.TextElideMode.ElideMiddle, int(width))
        p.drawText(QRectF(text_left, rect.center().y() - 20, width, 22),
                   Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignLeft, name)
        p.setFont(ui_font(8.5))
        p.setPen(QColor(Colors.TEXT_FAINT))
        label = tr(CATEGORY_LABELS.get(item.category, item.category.label))
        p.drawText(QRectF(text_left, rect.center().y() + 3, width, 18),
                   Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft, label)

    def _paint_status(self, p: QPainter, rect: QRectF, item: DownloadItem) -> None:
        left = rect.left() + 8
        width = min(rect.width() - 20, 170)
        progress = item.progress
        top_line = QRectF(left, rect.center().y() - 18, rect.width() - 12, 18)

        glyph, color, text = None, "#d6d6de", item.status.label
        if item.status is S.COMPLETED:
            text = tr("Complete")
        elif item.status is S.DOWNLOADING:
            if item.downloaded == 0 and item.total_size is None:
                text = tr("Connecting…")
            else:
                text = f"{progress * 100:.0f}%" if progress is not None else tr("Downloading")
                if item.downloaded:
                    text += f"  ·  {human_size(item.downloaded)}"
        elif item.status is S.PAUSED:
            glyph, color = Glyph.PAUSE, Colors.WARNING
            text = tr("Paused") + (f"  ·  {progress * 100:.0f}%" if progress else "")
        elif item.status is S.FAILED:
            glyph, color, text = Glyph.ERROR, Colors.DANGER, tr("Failed")
        elif item.status is S.QUEUED:
            color = Colors.TEXT_MUTED
            text = tr("Queued") + (f"  ·  {progress * 100:.0f}%" if progress else "")

        x = left
        if glyph:
            p.setFont(icon_font(12))
            p.setPen(QColor(color))
            p.drawText(QRectF(x, top_line.top(), 16, top_line.height()), Qt.AlignmentFlag.AlignCenter, glyph)
            x += 22
        p.setFont(ui_font(9.5, QFont.Weight.Medium if item.status is S.DOWNLOADING else QFont.Weight.Normal))
        p.setPen(QColor(color if item.status is not S.DOWNLOADING else Colors.TEXT))
        p.drawText(QRectF(x, top_line.top(), top_line.width() - (x - left), top_line.height()),
                   Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text)

        bar = QRectF(left, rect.center().y() + 6, width, 6)
        if item.status is S.COMPLETED:
            return
        if item.status is S.DOWNLOADING and progress is None:
            # Unknown size: an empty track; the text shows the amount received.
            paint_gradient_bar(p, bar, 0.0)
            return
        if progress is not None:
            paint_gradient_bar(p, bar, progress, dim=item.status is not S.DOWNLOADING)

    # -- interaction -----------------------------------------------------

    def editorEvent(self, event, model, option, index) -> bool:
        if index.column() != Column.SELECT:
            return False
        if event.type() == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
            return True  # swallow: the release toggles
        if event.type() == QEvent.Type.MouseButtonRelease and event.button() == Qt.MouseButton.LeftButton:
            self._view.selectionModel().select(
                index, QItemSelectionModel.SelectionFlag.Toggle | QItemSelectionModel.SelectionFlag.Rows)
            return True
        return False
