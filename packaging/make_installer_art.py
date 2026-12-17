"""Draw the dark installer artwork (packaging/installer-art/*.bmp).

Inno Setup shows a tall image on the Welcome and Finished pages and a small
one at the top right of the other pages. Each comes in several sizes so the
wizard stays sharp at 100–250 % display scaling. Run by build_release.py.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if os.name == "nt":  # the offscreen platform does not know where Windows keeps fonts
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\\Windows"), "Fonts"))

from PySide6.QtCore import QPointF, QRectF, Qt  # noqa: E402
from PySide6.QtGui import (  # noqa: E402
    QColor,
    QFont,
    QGuiApplication,
    QImage,
    QLinearGradient,
    QPainter,
    QPen,
    QRadialGradient,
)
from PySide6.QtSvg import QSvgRenderer  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "packaging" / "installer-art"
LOGO = ROOT / "assets" / "fidm.svg"

BACKGROUND = QColor("#090c0a")
SURFACE = QColor("#0f1411")
NEON = QColor("#2ee66f")
LIME = QColor("#9dff3c")
EMERALD = QColor("#0f9f4f")
TEXT = QColor("#e4efe7")
MUTED = QColor("#869489")

# Inno Setup's own size steps (100, 125, 150, 175, 200, 225, 250 %).
SCALES = (1.0, 1.25, 1.5, 1.75, 2.0, 2.25, 2.5)
LARGE = (164, 314)
SMALL = (55, 55)


def _logo(painter: QPainter, rect: QRectF, glow: bool = True) -> None:
    if glow:
        halo = QRadialGradient(rect.center(), rect.width() * 0.95)
        halo.setColorAt(0.0, QColor(46, 230, 111, 90))
        halo.setColorAt(0.55, QColor(46, 230, 111, 22))
        halo.setColorAt(1.0, QColor(46, 230, 111, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(halo)
        grow = rect.width() * 0.9
        painter.drawEllipse(rect.adjusted(-grow, -grow, grow, grow))
    QSvgRenderer(str(LOGO)).render(painter, rect)


def large(scale: float) -> QImage:
    w, h = round(LARGE[0] * scale), round(LARGE[1] * scale)
    image = QImage(w, h, QImage.Format.Format_RGB32)
    image.fill(BACKGROUND)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    s = scale

    # Soft green light from the top and a faint grid.
    top = QRadialGradient(QPointF(w * 0.5, h * 0.28), w * 1.05)
    top.setColorAt(0.0, QColor(23, 69, 43, 200))
    top.setColorAt(1.0, QColor(9, 12, 10, 0))
    p.fillRect(image.rect(), top)
    p.setPen(QPen(QColor(46, 230, 111, 14), max(1.0, s)))
    step = 18 * s
    x = 0.0
    while x < w:
        p.drawLine(QPointF(x, 0), QPointF(x, h))
        x += step
    y = 0.0
    while y < h:
        p.drawLine(QPointF(0, y), QPointF(w, y))
        y += step

    size = 76 * s
    _logo(p, QRectF((w - size) / 2, 58 * s, size, size))

    title = QFont("Segoe UI", 1)
    title.setPixelSize(round(30 * s))
    title.setWeight(QFont.Weight.Bold)
    title.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 108)
    p.setFont(title)
    p.setPen(TEXT)
    p.drawText(QRectF(0, 150 * s, w, 40 * s), Qt.AlignmentFlag.AlignHCenter, "FIDM")

    sub = QFont("Segoe UI", 1)
    sub.setPixelSize(round(10.5 * s))
    p.setFont(sub)
    p.setPen(MUTED)
    p.drawText(QRectF(8 * s, 190 * s, w - 16 * s, 34 * s),
               Qt.AlignmentFlag.AlignHCenter | Qt.TextFlag.TextWordWrap,
               "Free Internet\nDownload Manager")

    bar = QLinearGradient(QPointF(w * 0.2, 0), QPointF(w * 0.8, 0))
    bar.setColorAt(0.0, EMERALD)
    bar.setColorAt(1.0, LIME)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(bar)
    p.drawRoundedRect(QRectF(w * 0.3, 238 * s, w * 0.4, 3 * s), 1.5 * s, 1.5 * s)

    foot = QFont("Segoe UI", 1)
    foot.setPixelSize(round(9 * s))
    p.setFont(foot)
    p.setPen(QColor("#55635a"))
    p.drawText(QRectF(0, h - 30 * s, w, 16 * s), Qt.AlignmentFlag.AlignHCenter, "Open source · MIT")

    edge = QLinearGradient(QPointF(0, 0), QPointF(0, h))
    edge.setColorAt(0.0, QColor(46, 230, 111, 0))
    edge.setColorAt(0.5, QColor(46, 230, 111, 160))
    edge.setColorAt(1.0, QColor(46, 230, 111, 0))
    p.fillRect(QRectF(w - max(1.0, s), 0, max(1.0, s), h), edge)
    p.end()
    return image


def small(scale: float) -> QImage:
    w, h = round(SMALL[0] * scale), round(SMALL[1] * scale)
    image = QImage(w, h, QImage.Format.Format_RGB32)
    image.fill(QColor("#1e1e1e"))  # matches Inno Setup's dark page header
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    margin = w * 0.1
    QSvgRenderer(str(LOGO)).render(p, QRectF(margin, margin, w - 2 * margin, h - 2 * margin))
    p.end()
    return image


def main() -> int:
    app = QGuiApplication.instance() or QGuiApplication(sys.argv)  # noqa: F841 - fonts need it
    OUT.mkdir(parents=True, exist_ok=True)
    for scale in SCALES:
        tag = f"{round(scale * 100)}"
        large(scale).save(str(OUT / f"wizard-{tag}.bmp"), "BMP")
        small(scale).save(str(OUT / f"wizard-small-{tag}.bmp"), "BMP")
    large(2.0).save(str(OUT / "preview-large.png"), "PNG")
    print(f"Installer artwork written to {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
