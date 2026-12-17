"""Browser integration page: registration status, install / remove, and
how to load the extension."""

from __future__ import annotations

import logging
import sys

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from core.paths import AppPaths
from desktop.ui.icons import Glyph, icon_style
from desktop.ui.page import Page
from desktop.ui.shell import reveal_in_explorer
from desktop.ui.theme import Colors
from desktop.i18n import tr, tr_message
from native_host import registration

log = logging.getLogger(__name__)

_STEPS = (
    "Click <b>Install / Repair</b> above (once).",
    "<b>Chrome, Brave or Edge:</b> open <b>chrome://extensions</b> (or brave://extensions, "
    "edge://extensions), turn on <b>Developer mode</b>, click <b>Load unpacked</b> and paste the path "
    "from <b>Copy extension folder path</b> into the folder window.",
    "<b>Firefox:</b> open <b>about:debugging#/runtime/this-firefox</b>, click <b>Load Temporary Add-on…</b> "
    "and choose <b>manifest.json</b> in the folder from <b>Copy Firefox folder path</b>. Firefox removes "
    "such add-ons when it closes, so repeat this after a restart.",
    "Restart the browser once. A <b>Download with FIDM</b> button now appears on videos, links get a "
    "<b>Download with FIDM</b> menu item, and browser downloads are sent to FIDM.",
)


def _card() -> tuple[QFrame, QVBoxLayout]:
    card = QFrame()
    card.setObjectName("Card")
    layout = QVBoxLayout(card)
    layout.setContentsMargins(20, 16, 20, 18)
    layout.setSpacing(10)
    return card, layout


class BrowserPage(Page):
    def __init__(self, paths: AppPaths) -> None:
        super().__init__(tr("Browser Integration"),
                         tr("Send downloads and videos from Chrome, Brave, Edge and Firefox to FIDM."))
        self._paths = paths

        status_card, status_layout = _card()
        heading = QLabel(tr("Status"))
        heading.setStyleSheet("font-size: 11pt; font-weight: 600;")
        status_layout.addWidget(heading)
        self._grid = QGridLayout()
        self._grid.setHorizontalSpacing(14)
        self._grid.setVerticalSpacing(8)
        self._rows: dict[str, tuple[QLabel, QLabel]] = {}
        for row, (browser, (label, _)) in enumerate(registration.BROWSERS.items()):
            icon = QLabel(Glyph.GLOBE)
            icon.setStyleSheet(icon_style(16, Colors.TEXT_MUTED))
            name = QLabel(label)
            state_icon = QLabel()
            state = QLabel()
            self._grid.addWidget(icon, row, 0)
            self._grid.addWidget(name, row, 1)
            self._grid.addWidget(state_icon, row, 2)
            self._grid.addWidget(state, row, 3)
            self._rows[browser] = (state_icon, state)
        self._grid.setColumnStretch(3, 1)
        status_layout.addLayout(self._grid)

        id_row = QHBoxLayout()
        id_label = QLabel(tr("Extension ID: {id}", id=registration.EXTENSION_ID))
        id_label.setObjectName("CardHint")
        id_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        id_row.addWidget(id_label)
        id_row.addStretch()
        status_layout.addLayout(id_row)

        buttons = QHBoxLayout()
        self.install_button = QPushButton(tr("Install / Repair"))
        self.install_button.setObjectName("Primary")
        self.remove_button = QPushButton(tr("Remove"))
        self.folder_button = QPushButton(tr("Open extension folder"))
        self.copy_button = QPushButton(tr("Copy extensions page address"))
        self.copy_path_button = QPushButton(tr("Copy extension folder path"))
        self.copy_path_button.setToolTip(tr(
            "Paste it into the address bar of the folder window that “Load unpacked” opens."))
        self.copy_firefox_button = QPushButton(tr("Copy Firefox folder path"))
        self.copy_firefox_button.setToolTip(tr(
            "Firefox: in “Load Temporary Add-on…”, paste it and choose manifest.json."))
        for button in (self.install_button, self.remove_button, self.folder_button, self.copy_button,
                       self.copy_path_button, self.copy_firefox_button):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            buttons.addWidget(button)
        buttons.addStretch()
        status_layout.addLayout(buttons)
        self.root.addWidget(status_card)

        steps_card, steps_layout = _card()
        steps_heading = QLabel(tr("Set up the extension"))
        steps_heading.setStyleSheet("font-size: 11pt; font-weight: 600;")
        steps_layout.addWidget(steps_heading)
        for number, text in enumerate(_STEPS, 1):
            row = QHBoxLayout()
            badge = QLabel(str(number))
            badge.setFixedSize(24, 24)
            badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            badge.setStyleSheet(f"background: {Colors.ACCENT_SOFT}; color: {Colors.ACCENT_HOVER};"
                                "border-radius: 12px; font-weight: 600;")
            label = QLabel(tr(text))
            label.setWordWrap(True)
            row.addWidget(badge, 0, Qt.AlignmentFlag.AlignTop)
            row.addSpacing(6)
            row.addWidget(label, 1)
            steps_layout.addLayout(row)
        note = QLabel(tr(
            "Videos from direct files (MP4, WebM…), streamed videos (HLS/DASH) and YouTube can be downloaded; "
            "you choose from the qualities the source really has. DRM-protected video "
            "(Netflix, Disney+…) and live streams are not downloaded. "
            "The extension sends FIDM only what you click or download; cookies go to FIDM on "
            "this computer only and are not saved."
        ))
        note.setObjectName("CardHint")
        note.setWordWrap(True)
        steps_layout.addSpacing(4)
        steps_layout.addWidget(note)
        self.root.addWidget(steps_card)
        self.root.addStretch()

        self.install_button.clicked.connect(self._install)
        self.remove_button.clicked.connect(self._remove)
        self.folder_button.clicked.connect(lambda: reveal_in_explorer(registration.extension_dir()))
        self.copy_button.clicked.connect(lambda: self._copy(self.copy_button, "chrome://extensions"))
        self.copy_path_button.clicked.connect(
            lambda: self._copy(self.copy_path_button, str(registration.extension_dir())))
        self.copy_firefox_button.clicked.connect(
            lambda: self._copy(self.copy_firefox_button, str(registration.firefox_extension_dir())))
        self.refresh()

    def _copy(self, button: QPushButton, text: str) -> None:
        QGuiApplication.clipboard().setText(text)
        label = button.text()
        if label == tr("Copied ✓"):
            return
        button.setText(tr("Copied ✓"))
        QTimer.singleShot(1500, lambda: button.setText(label))

    def on_shown(self) -> None:
        self.refresh()

    def refresh(self) -> None:
        if sys.platform != "win32":
            return
        try:
            statuses = registration.status(self._paths)
        except OSError:
            log.exception("Could not read the browser registration")
            return
        for item in statuses:
            icon, text = self._rows[item.browser]
            if item.ok:
                icon.setText(Glyph.FINISHED)
                icon.setStyleSheet(icon_style(16, Colors.SUCCESS))
                text.setText(tr("Connected to this FIDM"))
            elif item.registered:
                icon.setText(Glyph.ERROR)
                icon.setStyleSheet(icon_style(16, Colors.WARNING))
                text.setText(tr("Registered, but for another FIDM location — click Install / Repair"))
            else:
                icon.setText(Glyph.ERROR)
                icon.setStyleSheet(icon_style(16, Colors.TEXT_FAINT))
                text.setText(tr("Not installed"))
        self.remove_button.setEnabled(any(s.registered for s in statuses))

    def _install(self) -> None:
        try:
            registration.install(self._paths)
        except OSError as exc:
            QMessageBox.warning(self, tr("Browser integration"), tr("Registration failed:\n{error}", error=exc))
        self.refresh()

    def _remove(self) -> None:
        try:
            registration.uninstall(self._paths)
        except OSError as exc:
            QMessageBox.warning(self, tr("Browser integration"), tr("Removing failed:\n{error}", error=exc))
        self.refresh()
