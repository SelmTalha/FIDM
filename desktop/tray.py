"""FIDM's icon in the Windows notification area (next to the clock).

With it FIDM keeps running when its window is closed, so the browser
extension can always hand over downloads.
"""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from desktop.i18n import tr


class TrayIcon(QObject):
    openRequested = Signal()
    addUrlRequested = Signal()
    pauseAllRequested = Signal()
    quitRequested = Signal()

    def __init__(self, icon: QIcon, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._tray = QSystemTrayIcon(icon, self)
        self._tray.setToolTip(tr("FIDM — Free Internet Download Manager"))
        menu = QMenu()
        menu.addAction(tr("Open FIDM"), self.openRequested.emit)
        menu.addAction(tr("Add URL…"), self.addUrlRequested.emit)
        menu.addAction(tr("Stop All"), self.pauseAllRequested.emit)
        menu.addSeparator()
        menu.addAction(tr("Exit FIDM"), self.quitRequested.emit)
        self._menu = menu  # QSystemTrayIcon does not take ownership
        self._tray.setContextMenu(menu)
        self._tray.activated.connect(self._activated)
        self._told_about_tray = False

    @staticmethod
    def available() -> bool:
        return QSystemTrayIcon.isSystemTrayAvailable()

    def show(self) -> None:
        self._tray.show()

    def hide(self) -> None:
        self._tray.hide()

    def set_status(self, active: int) -> None:
        text = tr("FIDM — Free Internet Download Manager")
        if active:
            text += "\n" + tr("{count} downloading", count=active)
        self._tray.setToolTip(text)

    def tell_still_running(self) -> None:
        """Once per run: explain why closing the window did not quit."""
        if self._told_about_tray:
            return
        self._told_about_tray = True
        self._tray.showMessage(
            tr("FIDM is still running"),
            tr("FIDM keeps running here so the browser extension can send downloads. "
               "Right-click this icon and choose Exit FIDM to quit."),
            QSystemTrayIcon.MessageIcon.Information, 6000)

    def tell_update(self, version: str) -> None:
        self._tray.showMessage(
            tr("FIDM {version} is available", version=version),
            tr("Open FIDM and click the Update button at the top to install it."),
            QSystemTrayIcon.MessageIcon.Information, 8000)

    def _activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger,
                      QSystemTrayIcon.ActivationReason.DoubleClick):
            self.openRequested.emit()
