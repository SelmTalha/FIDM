"""FIDM dark theme: colour tokens, Qt palette and the application stylesheet."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication, QGraphicsDropShadowEffect, QWidget

ASSETS = (Path(__file__).resolve().parents[2] / "assets").as_posix()


class Colors:
    # Dark, green-tinted greys with a neon-green accent ("Doom green").
    WINDOW = "#090c0a"
    SIDEBAR = "#090c0a"
    SURFACE = "#0f1411"
    SURFACE_ALT = "#141b16"
    SURFACE_HOVER = "#1a231d"
    BORDER = "#1b241e"
    BORDER_STRONG = "#29362d"
    TEXT = "#e4efe7"
    TEXT_SOFT = "#c3cfc6"
    TEXT_MUTED = "#869489"
    TEXT_FAINT = "#55635a"
    ACCENT = "#2ee66f"
    ACCENT_HOVER = "#5cff92"
    ACCENT_PRESSED = "#1fb857"
    ACCENT_SOFT = "#10261a"
    ON_ACCENT = "#03120a"  # text and icons drawn on the neon accent
    # Highlighted rows and selected text: a deep green with white text, so the
    # neon never sits behind text (white on #17452b is about 10:1 contrast).
    SELECTION = "#17452b"
    SELECTION_TEXT = "#ffffff"
    GRADIENT_START = "#0f9f4f"  # emerald → lime, used for progress and highlights
    GRADIENT_END = "#9dff3c"
    SUCCESS = "#4ade80"
    WARNING = "#fbbf24"
    DANGER = "#ff6b6b"
    INFO = "#5eead4"


STATUS_COLORS = {
    "queued": Colors.TEXT_MUTED,
    "downloading": Colors.ACCENT_HOVER,
    "paused": Colors.WARNING,
    "completed": Colors.SUCCESS,
    "failed": Colors.DANGER,
}

UI_FONT_FAMILIES = ["Segoe UI Variable Text", "Segoe UI", "Arial"]


def ui_font(point_size: float = 9.5, weight: QFont.Weight = QFont.Weight.Normal) -> QFont:
    font = QFont()
    font.setFamilies(UI_FONT_FAMILIES)
    font.setPointSizeF(point_size)
    font.setWeight(weight)
    return font


STYLESHEET = f"""
* {{
    color: {Colors.TEXT};
    font-family: "Segoe UI Variable Text", "Segoe UI";
    font-size: 9.5pt;
    outline: none;
}}
QMainWindow, QDialog {{ background: {Colors.WINDOW}; }}
QWidget#Page {{ background: transparent; }}

QLabel#PageTitle {{ font-size: 18pt; font-weight: 600; }}
QLabel#PageSubtitle, QLabel#Muted {{ color: {Colors.TEXT_MUTED}; }}
QLabel#SectionTitle {{ font-size: 11pt; font-weight: 600; }}
QLabel#CardTitle {{ color: {Colors.TEXT_MUTED}; font-size: 9pt; }}
QLabel#CardValue {{ font-size: 18pt; font-weight: 600; }}
QLabel#CardHint {{ color: {Colors.TEXT_FAINT}; font-size: 8.5pt; }}
QLabel#ErrorText {{ color: {Colors.DANGER}; }}
QLabel#Chip {{
    background: {Colors.ACCENT_SOFT}; color: {Colors.ACCENT_HOVER};
    border-radius: 9px; padding: 2px 10px; font-size: 8.5pt; font-weight: 600;
}}
QLabel#ChipWarning {{
    background: #3a2a10; color: {Colors.WARNING};
    border-radius: 9px; padding: 2px 10px; font-size: 8.5pt; font-weight: 600;
}}

QFrame#Card {{
    background: {Colors.SURFACE_ALT}; border: 1px solid {Colors.BORDER}; border-radius: 12px;
}}
QFrame#Panel {{
    background: {Colors.SURFACE}; border: 1px solid {Colors.BORDER}; border-radius: 16px;
}}
QFrame#ContentPanel {{
    background: {Colors.SURFACE}; border: 1px solid {Colors.BORDER}; border-radius: 16px;
}}
QFrame#ToolbarSeparator {{ background: {Colors.BORDER_STRONG}; }}
QFrame#HorizontalRule {{ background: {Colors.BORDER}; }}
QWidget#HeaderBar {{ background: {Colors.WINDOW}; }}

QMenuBar {{ background: transparent; padding: 0; }}
QMenuBar::item {{ background: transparent; color: {Colors.TEXT_SOFT}; padding: 6px 12px; border-radius: 6px; font-size: 10pt; }}
QMenuBar::item:selected {{ background: {Colors.SURFACE_ALT}; color: {Colors.TEXT}; }}
QMenuBar::item:pressed {{ background: {Colors.SURFACE_HOVER}; }}

QFrame#SearchBox, QFrame#AddUrlBar {{
    background: {Colors.SURFACE_ALT}; border: 1px solid {Colors.BORDER}; border-radius: 12px;
}}
QFrame#SearchBox QLineEdit, QFrame#AddUrlBar QLineEdit {{
    background: transparent; border: none; padding: 0; font-size: 10pt;
}}

QToolButton#ToolbarButton {{
    background: transparent; border: none; border-radius: 10px;
    padding: 6px 4px 4px 4px; color: #aab8ae; font-size: 9pt;
}}
QToolButton#ToolbarButton:hover {{ background: {Colors.SURFACE_ALT}; color: {Colors.TEXT}; }}
QToolButton#ToolbarButton:pressed {{ background: {Colors.SURFACE_HOVER}; }}
QToolButton#ToolbarButton:checked {{ background: {Colors.ACCENT_SOFT}; color: {Colors.TEXT}; }}
QToolButton#ToolbarButton:disabled {{ color: {Colors.TEXT_FAINT}; }}

QPushButton#Gradient {{
    border: none; border-radius: 14px; padding: 10px 18px; color: {Colors.ON_ACCENT}; font-weight: 700;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                                stop:0 {Colors.GRADIENT_START}, stop:1 {Colors.GRADIENT_END});
}}
QPushButton#Gradient:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #19c064, stop:1 #b8ff6a);
}}
QTableView#DownloadTable {{ background: transparent; border: none; border-radius: 0; }}
QTableView#DownloadTable::item {{ border-bottom: none; padding: 0; }}
QTableView#DownloadTable::item:selected {{ background: transparent; }}
QTableView#DownloadTable::item:hover {{ background: transparent; }}
QTableView#DownloadTable QHeaderView::section {{
    font-size: 9.5pt; font-weight: 500; color: #8f9d93; padding: 8px 8px; border-bottom: none;
}}

QPushButton {{
    background: {Colors.SURFACE_ALT}; border: 1px solid {Colors.BORDER_STRONG};
    border-radius: 6px; padding: 6px 14px;
}}
QPushButton:hover {{ background: {Colors.SURFACE_HOVER}; }}
QPushButton:pressed {{ background: {Colors.SURFACE}; }}
QPushButton:disabled {{ color: {Colors.TEXT_FAINT}; border-color: {Colors.BORDER}; }}
QPushButton#Primary {{
    background: {Colors.ACCENT}; border: 1px solid {Colors.ACCENT}; color: {Colors.ON_ACCENT}; font-weight: 600;
}}
QPushButton#Primary:hover {{ background: {Colors.ACCENT_HOVER}; }}
QPushButton#Primary:pressed {{ background: {Colors.ACCENT_PRESSED}; }}
QPushButton#Primary:disabled {{ background: {Colors.ACCENT_SOFT}; border-color: {Colors.ACCENT_SOFT}; color: {Colors.TEXT_MUTED}; }}
QPushButton#Danger:hover {{ background: #3a1414; border-color: {Colors.DANGER}; }}
QToolButton {{ background: transparent; border: none; border-radius: 6px; padding: 4px; }}
QToolButton:hover {{ background: {Colors.SURFACE_HOVER}; }}

QLineEdit, QSpinBox, QComboBox {{
    background: {Colors.SURFACE_ALT}; border: 1px solid {Colors.BORDER_STRONG};
    border-radius: 6px; padding: 5px 8px;
    selection-background-color: {Colors.SELECTION}; selection-color: {Colors.SELECTION_TEXT};
}}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus {{ border-color: {Colors.ACCENT}; }}
QLineEdit:disabled {{ color: {Colors.TEXT_MUTED}; }}
QLineEdit#Search {{ padding-left: 10px; min-width: 220px; }}
QComboBox::drop-down {{ border: none; width: 26px; }}
QComboBox::down-arrow {{ image: url({ASSETS}/chevron-down.svg); width: 14px; height: 14px; }}
QSpinBox {{ padding-right: 22px; }}
QSpinBox::up-button {{ subcontrol-origin: border; subcontrol-position: top right; }}
QSpinBox::down-button {{ subcontrol-origin: border; subcontrol-position: bottom right; }}
QSpinBox::up-arrow {{ image: url({ASSETS}/chevron-up.svg); width: 12px; height: 12px; }}
QSpinBox::down-arrow {{ image: url({ASSETS}/chevron-down.svg); width: 12px; height: 12px; }}
QSpinBox::up-button:hover, QSpinBox::down-button:hover {{ background: {Colors.SURFACE_HOVER}; border-radius: 4px; }}
QComboBox QAbstractItemView {{
    background: {Colors.SURFACE_ALT}; border: 1px solid {Colors.BORDER_STRONG}; padding: 4px;
    selection-background-color: {Colors.SELECTION}; selection-color: {Colors.SELECTION_TEXT};
    outline: none;
}}
QComboBox QAbstractItemView::item {{
    min-height: 28px; padding: 0 10px; border-radius: 6px; color: {Colors.TEXT};
    border-left: 3px solid transparent;
}}
QComboBox QAbstractItemView::item:hover {{ background: {Colors.SURFACE_HOVER}; color: {Colors.SELECTION_TEXT}; }}
QComboBox QAbstractItemView::item:selected {{
    background: {Colors.SELECTION}; color: {Colors.SELECTION_TEXT}; border-left: 3px solid {Colors.ACCENT};
}}
QSpinBox::up-button, QSpinBox::down-button {{ width: 16px; border: none; }}

QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{
    width: 16px; height: 16px; border-radius: 4px;
    border: 1px solid {Colors.BORDER_STRONG}; background: {Colors.SURFACE_ALT};
}}
QCheckBox::indicator:checked {{
    background: {Colors.ACCENT}; border-color: {Colors.ACCENT}; image: url({ASSETS}/check.svg);
}}
QCheckBox::indicator:hover {{ border-color: {Colors.ACCENT}; }}

QTableView, QListWidget, QTreeWidget {{
    background: {Colors.SURFACE}; alternate-background-color: {Colors.SURFACE};
    border: 1px solid {Colors.BORDER}; border-radius: 10px;
    gridline-color: transparent;
    selection-background-color: {Colors.ACCENT_SOFT}; selection-color: {Colors.TEXT};
}}
QTableView::item, QTreeWidget::item {{ padding: 0 8px; border-bottom: 1px solid {Colors.BORDER}; }}
QTableView::item:hover, QTreeWidget::item:hover {{ background: {Colors.SURFACE_ALT}; }}
QTableView::item:selected, QTreeWidget::item:selected {{ background: {Colors.ACCENT_SOFT}; }}
QListWidget::item {{ padding: 6px 8px; border-bottom: 1px solid {Colors.BORDER}; }}
QHeaderView {{ background: transparent; }}
QHeaderView::section {{
    background: transparent; color: {Colors.TEXT_MUTED}; border: none;
    border-bottom: 1px solid {Colors.BORDER}; padding: 8px; font-size: 8.5pt; font-weight: 600;
}}
QTableCornerButton::section {{ background: {Colors.SURFACE}; border: none; }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {Colors.BORDER_STRONG}; border-radius: 4px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {Colors.TEXT_FAINT}; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {Colors.BORDER_STRONG}; border-radius: 4px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

QMenu {{
    background: {Colors.SURFACE_ALT}; border: 1px solid {Colors.BORDER_STRONG};
    border-radius: 8px; padding: 4px;
}}
QMenu::item {{ padding: 6px 24px 6px 12px; border-radius: 4px; }}
QMenu::item:selected {{ background: {Colors.SELECTION}; color: {Colors.SELECTION_TEXT}; }}
QMenu::item:disabled {{ color: {Colors.TEXT_FAINT}; }}
QMenu::separator {{ height: 1px; background: {Colors.BORDER}; margin: 4px 6px; }}

QToolTip {{
    background: {Colors.SURFACE_ALT}; color: {Colors.TEXT};
    border: 1px solid {Colors.BORDER_STRONG}; padding: 4px 6px;
}}
QStatusBar {{ background: {Colors.SIDEBAR}; color: {Colors.TEXT_MUTED}; border-top: 1px solid {Colors.BORDER}; }}
QStatusBar QLabel {{ color: {Colors.TEXT_MUTED}; padding: 0 8px; font-size: 8.5pt; }}
QMessageBox {{ background: {Colors.WINDOW}; }}
QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
"""


def apply_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    palette = QPalette()
    roles = {
        QPalette.ColorRole.Window: Colors.WINDOW,
        QPalette.ColorRole.WindowText: Colors.TEXT,
        QPalette.ColorRole.Base: Colors.SURFACE,
        QPalette.ColorRole.AlternateBase: Colors.SURFACE_ALT,
        QPalette.ColorRole.Text: Colors.TEXT,
        QPalette.ColorRole.Button: Colors.SURFACE_ALT,
        QPalette.ColorRole.ButtonText: Colors.TEXT,
        QPalette.ColorRole.Highlight: Colors.SELECTION,
        QPalette.ColorRole.HighlightedText: Colors.SELECTION_TEXT,
        QPalette.ColorRole.ToolTipBase: Colors.SURFACE_ALT,
        QPalette.ColorRole.ToolTipText: Colors.TEXT,
        QPalette.ColorRole.PlaceholderText: Colors.TEXT_FAINT,
        QPalette.ColorRole.Link: Colors.ACCENT_HOVER,
    }
    for role, color in roles.items():
        palette.setColor(role, QColor(color))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, QColor(Colors.TEXT_FAINT))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, QColor(Colors.TEXT_FAINT))
    app.setPalette(palette)
    app.setFont(ui_font())
    app.setStyleSheet(STYLESHEET)


def soft_shadow(widget: QWidget, color: str = "#000000", alpha: int = 150, blur: int = 28,
                dy: float = 6) -> None:
    """A soft drop shadow (or, with an accent colour and no offset, a glow).

    Use on small or mostly static widgets: Qt renders an effect's widget
    through an off-screen buffer on every repaint.
    """
    effect = QGraphicsDropShadowEffect(widget)
    shade = QColor(color)
    shade.setAlpha(alpha)
    effect.setColor(shade)
    effect.setBlurRadius(blur)
    effect.setOffset(0, dy)
    widget.setGraphicsEffect(effect)


def neon_glow(widget: QWidget, alpha: int = 110, blur: int = 26) -> None:
    soft_shadow(widget, Colors.ACCENT, alpha, blur, 0)
