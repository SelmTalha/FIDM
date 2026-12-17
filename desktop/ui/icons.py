"""Icon glyphs from the Windows icon font (Segoe Fluent Icons / MDL2 Assets).

Using the system icon font keeps icons crisp at every DPI and matches the
look of native Windows 11 apps. On systems without either font the glyph
is simply not drawn and the text label carries the meaning.
"""

from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QGuiApplication, QIcon, QPainter, QPixmap


class Glyph:
    HOME = ""
    DOWNLOAD = ""
    VIDEO = ""
    AUDIO = ""
    DOCUMENT = ""
    ARCHIVE = ""
    PROGRAM = ""
    IMAGE = ""
    OTHER = ""
    COLLECTION = ""
    UNFINISHED = ""
    FINISHED = ""
    QUEUE = ""
    CALENDAR = ""
    GLOBE = ""
    SETTINGS = ""
    ADD = ""
    PAUSE = ""
    PLAY = ""
    STOP = ""
    STOP_ALL = ""
    DELETE = ""
    RETRY = ""
    FOLDER = ""
    SPEED = ""
    CHECK = ""
    ERROR = ""
    LINK = ""
    DATA = ""
    CLOCK = ""
    SEARCH = ""
    CHEVRON_DOWN = ""
    CHEVRON_UP = ""
    DRIVE = ""


@lru_cache(maxsize=1)
def icon_font_family() -> str | None:
    families = set(QFontDatabase.families())
    for family in ("Segoe Fluent Icons", "Segoe MDL2 Assets"):
        if family in families:
            return family
    return None


def icon_font(pixel_size: int = 16) -> QFont:
    font = QFont(icon_font_family() or "")
    font.setPixelSize(pixel_size)
    return font


def icon_style(pixel_size: int, color: str) -> str:
    """Stylesheet for a QLabel showing a glyph.

    Widgets must get the icon font through a stylesheet: the application
    stylesheet sets a font on every widget and would override setFont().
    """
    family = icon_font_family() or "Segoe UI"
    return (f'font-family: "{family}"; font-size: {pixel_size}px; color: {color}; '
            "background: transparent; padding: 0;")


def _glyph_pixmap(glyph: str, size: int, color: str) -> QPixmap:
    ratio = QGuiApplication.instance().devicePixelRatio() if QGuiApplication.instance() else 1.0
    pixmap = QPixmap(int(size * ratio), int(size * ratio))
    pixmap.setDevicePixelRatio(ratio)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    painter.setFont(icon_font(int(size * 0.9)))
    painter.setPen(QColor(color))
    painter.drawText(QRectF(0, 0, size, size), Qt.AlignmentFlag.AlignCenter, glyph)
    painter.end()
    return pixmap


def glyph_icon(glyph: str, color: str, disabled_color: str, size: int = 24) -> QIcon:
    """A QIcon drawn from a font glyph, with a dimmed disabled state."""
    icon = QIcon()
    icon.addPixmap(_glyph_pixmap(glyph, size, color), QIcon.Mode.Normal)
    icon.addPixmap(_glyph_pixmap(glyph, size, disabled_color), QIcon.Mode.Disabled)
    return icon


def has_icon_font() -> bool:
    return icon_font_family() is not None
