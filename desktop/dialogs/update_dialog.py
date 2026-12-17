"""Help → Check for Updates: the installed and the latest version, the
release notes, and an Update button that installs the new version."""

from __future__ import annotations

import threading

from PySide6.QtCore import QObject, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
)

from core import RELEASE_LABEL, __version__, updater
from desktop.i18n import tr, tr_message


def version_text(version: str = __version__) -> str:
    return f"{version} {RELEASE_LABEL}".strip()


class UpdateSignals(QObject):
    checked = Signal(object)      # updater.Release, or str (error)
    progress = Signal(int, int)   # received, total
    downloaded = Signal(object)   # Path, or str (error)


def check_in_background(signals: UpdateSignals) -> None:
    def work() -> None:
        try:
            signals.checked.emit(updater.latest_release())
        except updater.UpdateError as exc:
            signals.checked.emit(str(exc))
        except Exception as exc:  # noqa: BLE001 - shown to the user
            signals.checked.emit(f"{type(exc).__name__}: {exc}")

    threading.Thread(target=work, name="fidm-update-check", daemon=True).start()


class UpdateDialog(QDialog):
    """Checks GitHub when opened (or shows a release already found)."""

    quitRequested = Signal()

    def __init__(self, parent=None, release: updater.Release | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Check for Updates"))
        self.setMinimumWidth(560)
        self._release: updater.Release | None = None
        self._cancel = False
        self._busy = False
        self._kind = updater.install_kind()

        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        title = QLabel(tr("Check for Updates"))
        title.setObjectName("SectionTitle")
        layout.addWidget(title)
        self.installed = QLabel(tr("Installed version: {version}", version=version_text()))
        layout.addWidget(self.installed)
        self.latest = QLabel("")
        self.latest.setStyleSheet("font-weight: 600;")
        layout.addWidget(self.latest)
        self.status = QLabel("")
        self.status.setObjectName("Muted")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.notes = QTextBrowser()
        self.notes.setOpenExternalLinks(True)
        self.notes.setMinimumHeight(260)
        self.notes.hide()
        layout.addWidget(self.notes, 1)
        self.progress = QProgressBar()
        self.progress.setTextVisible(True)
        self.progress.hide()
        layout.addWidget(self.progress)

        buttons = QHBoxLayout()
        self.check_button = QPushButton(tr("Check Again"))
        self.page_button = QPushButton(tr("Open Release Page"))
        self.update_button = QPushButton(tr("Update Now"))
        self.update_button.setObjectName("Primary")
        self.close_button = QPushButton(tr("Close"))
        buttons.addWidget(self.check_button)
        buttons.addWidget(self.page_button)
        buttons.addStretch()
        buttons.addWidget(self.update_button)
        buttons.addWidget(self.close_button)
        layout.addLayout(buttons)

        self.check_button.clicked.connect(self.check)
        self.page_button.clicked.connect(self._open_page)
        self.update_button.clicked.connect(self._update)
        self.close_button.clicked.connect(self.reject)

        self._signals = UpdateSignals(self)
        self._signals.checked.connect(self._checked)
        self._signals.progress.connect(self._progress)
        self._signals.downloaded.connect(self._downloaded)

        self.update_button.hide()
        self.page_button.hide()
        if release is not None:
            self._checked(release)
        else:
            self.check()

    # -- checking ------------------------------------------------------------

    def check(self) -> None:
        self.check_button.setEnabled(False)
        self.update_button.hide()
        self.latest.setText("")
        self.status.setText(tr("Checking GitHub for a new version…"))
        check_in_background(self._signals)

    def _checked(self, result) -> None:
        self.check_button.setEnabled(True)
        if isinstance(result, str):
            self.status.setText(tr_message(result))
            self.page_button.show()
            return
        self._release = result
        shown = result.name.replace("FIDM ", "") or result.version
        if result.published:
            self.latest.setText(tr("Latest version: {version} ({date})", version=shown, date=result.published))
        else:
            self.latest.setText(tr("Latest version: {version}", version=shown))
        newer = updater.is_newer(result.version)
        if result.notes:
            self.notes.setMarkdown(result.notes)
            self.notes.show()
        self.page_button.show()
        if not newer:
            self.status.setText(tr("FIDM is up to date."))
            return
        if self._kind == updater.INSTALL_SETUP and result.setup_url:
            self.status.setText(tr("A new version is available. Update Now downloads it from GitHub, checks it "
                                   "and installs it; FIDM closes and starts again. Your downloads and settings "
                                   "are kept."))
            self.update_button.show()
            self.update_button.setDefault(True)
        elif self._kind == updater.INSTALL_SOURCE:
            self.status.setText(tr("A new version is available. FIDM is running from its source code: "
                                   "update it with git pull."))
        else:
            self.status.setText(tr("A new version is available. This copy was not installed with the setup "
                                   "wizard: download the new version from the release page."))

    # -- updating ------------------------------------------------------------

    def _update(self) -> None:
        release = self._release
        if release is None:
            return
        self._busy = True
        self._cancel = False
        self.update_button.setEnabled(False)
        self.check_button.setEnabled(False)
        self.close_button.setText(tr("Cancel"))
        self.progress.setRange(0, 0)
        self.progress.show()
        self.status.setText(tr("Downloading {name}…", name=release.setup_name))
        signals = self._signals

        def work() -> None:
            try:
                path = updater.download_setup(release, lambda done, total: signals.progress.emit(done, total),
                                              lambda: self._cancel)
                signals.downloaded.emit(path)
            except updater.UpdateError as exc:
                signals.downloaded.emit(str(exc))
            except Exception as exc:  # noqa: BLE001 - shown to the user
                signals.downloaded.emit(f"{type(exc).__name__}: {exc}")

        threading.Thread(target=work, name="fidm-update-download", daemon=True).start()

    def _progress(self, done: int, total: int) -> None:
        if total > 0:
            self.progress.setRange(0, 1000)
            self.progress.setValue(int(done * 1000 / total))
            self.progress.setFormat(f"{done / 1048576:.1f} / {total / 1048576:.1f} MB")

    def _downloaded(self, result) -> None:
        self._busy = False
        self.close_button.setText(tr("Close"))
        if isinstance(result, str):
            self.progress.hide()
            self.status.setText(tr_message(result))
            self.update_button.setEnabled(True)
            self.check_button.setEnabled(True)
            return
        self.progress.setRange(0, 1)
        self.progress.setValue(1)
        self.progress.setFormat(tr("Verified"))
        self.status.setText(tr("Installing… FIDM closes now and starts again when the update is done."))
        try:
            updater.start_installer(result, updater.installed_for_all_users())
        except updater.UpdateError as exc:
            self.status.setText(tr_message(str(exc)))
            self.update_button.setEnabled(True)
            return
        self.quitRequested.emit()

    def _open_page(self) -> None:
        url = self._release.page_url if self._release else updater.RELEASES_PAGE
        QDesktopServices.openUrl(QUrl(url))

    def reject(self) -> None:
        if self._busy:
            self._cancel = True
            return
        super().reject()
