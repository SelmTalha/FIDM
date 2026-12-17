"""Settings page bound to the central ConfigManager."""

from __future__ import annotations

from pathlib import Path

import threading

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from core import autostart
from core.config import LIMITS, LOG_LEVELS, ConfigManager
from core.paths import AppPaths
from core.security.download_validator import PathSecurityError, validate_save_dir
from core.streaming import ytdlp_update
from core.streaming.ffmpeg import find_ffmpeg
from desktop.dialogs.update_dialog import version_text
from desktop.ui.page import Page
from desktop.ui.shell import reveal_in_explorer
from desktop.i18n import LANGUAGES, language as current_language, tr, tr_message


def _section(title: str) -> tuple[QFrame, QFormLayout]:
    card = QFrame()
    card.setObjectName("Card")
    outer = QVBoxLayout(card)
    outer.setContentsMargins(20, 16, 20, 16)
    label = QLabel(title)
    label.setObjectName("SectionTitle")
    outer.addWidget(label)
    form = QFormLayout()
    form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    form.setHorizontalSpacing(24)
    form.setVerticalSpacing(12)
    outer.addLayout(form)
    return card, form


def _stacked(*widgets: QWidget) -> QWidget:
    holder = QWidget()
    layout = QVBoxLayout(holder)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(6)
    for widget in widgets:
        layout.addWidget(widget)
    return holder


def _with_hint(field: QWidget, text: str, expand: bool = False) -> QWidget:
    """A field with a short explanation underneath it."""
    holder = QWidget()
    layout = QVBoxLayout(holder)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(4)
    row = QHBoxLayout()
    row.addWidget(field, 1 if expand else 0)
    if not expand:
        row.addStretch()
    layout.addLayout(row)
    label = QLabel(text)
    label.setObjectName("CardHint")
    label.setWordWrap(True)
    layout.addWidget(label)
    return holder


class SettingsPage(Page):
    restartRequested = Signal()
    checkUpdatesRequested = Signal()

    def __init__(self, config: ConfigManager, paths: AppPaths) -> None:
        super().__init__(tr("Settings"), tr("Changes are saved to config.json in the FIDM data folder."))
        self._config = config
        self._paths = paths

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        column = QVBoxLayout(body)
        column.setContentsMargins(0, 0, 8, 0)
        column.setSpacing(14)

        # Downloads
        card, form = _section(tr("Downloads"))
        self.download_dir = QLineEdit()
        browse = QPushButton(tr("Browse…"))
        browse.clicked.connect(self._browse)
        row = QHBoxLayout()
        row.addWidget(self.download_dir, 1)
        row.addWidget(browse)
        form.addRow(tr("Download folder"), row)
        self.category_folders = QCheckBox(tr("Sort into sub-folders by type (Video, Audio, Documents, …)"))
        form.addRow("", self.category_folders)
        low, high = LIMITS["max_concurrent_downloads"]
        self.max_concurrent = QSpinBox()
        self.max_concurrent.setRange(low, high)
        self.max_concurrent.setFixedWidth(100)
        form.addRow(tr("Simultaneous downloads"), _with_hint(
            self.max_concurrent, tr("Global limit across all queues. Each queue also has its own limit.")))
        low, high = LIMITS["connections_per_download"]
        self.connections = QSpinBox()
        self.connections.setRange(low, high)
        self.connections.setFixedWidth(100)
        form.addRow(tr("Connections per download"), _with_hint(
            self.connections,
            tr("Most parallel connections for one file. FIDM opens fewer when a server limits them; "
               "servers without byte-range support always use one connection.")))
        low, high = LIMITS["speed_limit_kbps"]
        self.speed_limit = QSpinBox()
        self.speed_limit.setRange(low, high)
        self.speed_limit.setSingleStep(100)
        self.speed_limit.setSpecialValueText(tr("Unlimited"))
        self.speed_limit.setSuffix(" KB/s")
        self.speed_limit.setFixedWidth(140)
        form.addRow(tr("Speed limit"), _with_hint(
            self.speed_limit,
            tr("Maximum total download speed across all active downloads. Set 0 for unlimited.")))
        column.addWidget(card)

        # Interface
        card, form = _section(tr("Interface"))
        self.confirm_delete = QCheckBox(tr("Ask before removing downloads from the list"))
        form.addRow(tr("Confirmations"), self.confirm_delete)
        self.language = QComboBox()
        for code, name in LANGUAGES.items():
            self.language.addItem(name, code)
        self.language.setFixedWidth(160)
        form.addRow(tr("Language"), _with_hint(self.language, tr("Applied after FIDM restarts.")))
        self.close_to_tray = QCheckBox(tr("Keep FIDM running in the notification area when its window is closed"))
        self.start_with_windows = QCheckBox(tr("Start FIDM when Windows starts (hidden, in the notification area)"))
        form.addRow(tr("Background"), _with_hint(
            _stacked(self.close_to_tray, self.start_with_windows),
            tr("The browser extension can only send downloads while FIDM is running. "
               "If it is closed, the extension starts it for the first download, which takes a few seconds."),
            expand=True))
        column.addWidget(card)

        # Advanced
        card, form = _section(tr("Advanced"))
        self.log_level = QComboBox()
        self.log_level.addItems(LOG_LEVELS)
        self.log_level.setFixedWidth(140)
        form.addRow(tr("Log level"), self.log_level)
        self.ffmpeg_edit = QLineEdit()
        self.ffmpeg_edit.setPlaceholderText(tr("Found automatically"))
        ffmpeg_browse = QPushButton(tr("Browse…"))
        ffmpeg_browse.clicked.connect(self._browse_ffmpeg)
        ffmpeg_row = QHBoxLayout()
        ffmpeg_row.setContentsMargins(0, 0, 0, 0)
        ffmpeg_row.addWidget(self.ffmpeg_edit, 1)
        ffmpeg_row.addWidget(ffmpeg_browse)
        ffmpeg_widget = QWidget()
        ffmpeg_widget.setLayout(ffmpeg_row)
        self.ffmpeg_status = QLabel("")
        self.ffmpeg_status.setObjectName("CardHint")
        self.ffmpeg_status.setWordWrap(True)
        form.addRow(tr("FFmpeg"), _stacked(ffmpeg_widget, self.ffmpeg_status))
        self.check_updates = QCheckBox(tr("Check for a new FIDM version on GitHub when FIDM starts"))
        updates_button = QPushButton(tr("Check for Updates"))
        updates_button.clicked.connect(self.checkUpdatesRequested.emit)
        updates_version = QLabel(tr("Installed version: {version}", version=version_text()))
        updates_version.setObjectName("CardHint")
        updates_row = QHBoxLayout()
        updates_row.setContentsMargins(0, 0, 0, 0)
        updates_row.addWidget(updates_button)
        updates_row.addWidget(updates_version, 1)
        updates_widget = QWidget()
        updates_widget.setLayout(updates_row)
        form.addRow(tr("Updates"), _with_hint(
            _stacked(updates_widget, self.check_updates),
            tr("New versions are downloaded from FIDM's GitHub releases, checked (SHA-256) and installed "
               "over this one; downloads and settings are kept."), expand=True))
        self.ytdlp_button = QPushButton(tr("Update yt-dlp"))
        self.ytdlp_button.clicked.connect(self._update_ytdlp)
        self.ytdlp_status = QLabel("")
        self.ytdlp_status.setObjectName("CardHint")
        self.ytdlp_status.setWordWrap(True)
        ytdlp_row = QHBoxLayout()
        ytdlp_row.setContentsMargins(0, 0, 0, 0)
        ytdlp_row.addWidget(self.ytdlp_button)
        ytdlp_row.addWidget(self.ytdlp_status, 1)
        ytdlp_widget = QWidget()
        ytdlp_widget.setLayout(ytdlp_row)
        form.addRow(tr("yt-dlp"), _with_hint(
            ytdlp_widget,
            tr("Reads YouTube's video qualities. YouTube changes often; if YouTube videos stop working, "
               "update it here (downloads the official package from PyPI)."), expand=True))
        self._ytdlp_signals = _UpdateSignals()
        self._ytdlp_signals.finished.connect(self._ytdlp_finished)
        self._refresh_ytdlp_status()
        data_row = QHBoxLayout()
        data_label = QLabel(str(paths.root))
        data_label.setObjectName("Muted")
        data_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        open_data = QPushButton(tr("Open"))
        open_data.clicked.connect(lambda: reveal_in_explorer(paths.root))
        data_row.addWidget(data_label, 1)
        data_row.addWidget(open_data)
        data_widget = QWidget()
        data_widget.setLayout(data_row)
        data_row.setContentsMargins(0, 0, 0, 0)
        form.addRow(tr("Data folder"), _with_hint(
            data_widget, tr("Holds config.json, the download database (fidm.db) and logs."), expand=True))
        column.addWidget(card)
        column.addStretch()

        scroll.setWidget(body)
        self.root.addWidget(scroll, 1)

        buttons = QHBoxLayout()
        self.status = QLabel("")
        self.status.setObjectName("Muted")
        self.revert_button = QPushButton(tr("Revert"))
        self.save_button = QPushButton(tr("Save"))
        self.save_button.setObjectName("Primary")
        buttons.addWidget(self.status, 1)
        buttons.addWidget(self.revert_button)
        buttons.addWidget(self.save_button)
        self.root.addLayout(buttons)

        self.save_button.clicked.connect(self.save)
        self.revert_button.clicked.connect(self.load)
        for widget in (self.download_dir, self.ffmpeg_edit):
            widget.textChanged.connect(self._mark_dirty)
        self.ffmpeg_edit.textChanged.connect(self._refresh_ffmpeg_status)
        for widget in (self.category_folders, self.confirm_delete, self.close_to_tray,
                       self.start_with_windows, self.check_updates):
            widget.toggled.connect(self._mark_dirty)
        for widget in (self.max_concurrent, self.connections, self.speed_limit):
            widget.valueChanged.connect(self._mark_dirty)
        self.log_level.currentTextChanged.connect(self._mark_dirty)
        self.language.currentIndexChanged.connect(self._mark_dirty)
        self.load()

    def on_shown(self) -> None:
        if not self.save_button.isEnabled():
            self.load()

    def load(self) -> None:
        cfg = self._config.config
        widgets = (self.download_dir, self.category_folders, self.max_concurrent,
                   self.connections, self.speed_limit, self.confirm_delete, self.log_level, self.language,
                   self.close_to_tray, self.start_with_windows, self.ffmpeg_edit, self.check_updates)
        for w in widgets:
            w.blockSignals(True)
        self.download_dir.setText(cfg.download_dir)
        self.category_folders.setChecked(cfg.use_category_folders)
        self.max_concurrent.setValue(cfg.max_concurrent_downloads)
        self.connections.setValue(cfg.connections_per_download)
        self.speed_limit.setValue(cfg.speed_limit_kbps)
        self.confirm_delete.setChecked(cfg.confirm_delete)
        self.log_level.setCurrentText(cfg.log_level)
        self.language.setCurrentIndex(max(self.language.findData(cfg.language), 0))
        self.close_to_tray.setChecked(cfg.close_to_tray)
        self.check_updates.setChecked(cfg.check_updates)
        self.ffmpeg_edit.setText(cfg.ffmpeg_path)
        self._refresh_ffmpeg_status()
        # Windows' own startup list is the truth (the user may change it in Task Manager).
        self.start_with_windows.setChecked(autostart.is_enabled())
        for w in widgets:
            w.blockSignals(False)
        self._set_dirty(False)
        self.status.setText("")

    def save(self) -> None:
        try:
            folder = validate_save_dir(self.download_dir.text().strip())
        except PathSecurityError as exc:
            QMessageBox.warning(self, tr("Download folder"), tr_message(str(exc)))
            return
        self._config.update(
            download_dir=str(folder),
            use_category_folders=self.category_folders.isChecked(),
            max_concurrent_downloads=self.max_concurrent.value(),
            connections_per_download=self.connections.value(),
            speed_limit_kbps=self.speed_limit.value(),
            confirm_delete=self.confirm_delete.isChecked(),
            log_level=self.log_level.currentText(),
            language=self.language.currentData(),
            close_to_tray=self.close_to_tray.isChecked(),
            start_with_windows=self.start_with_windows.isChecked(),
            ffmpeg_path=self.ffmpeg_edit.text().strip(),
            check_updates=self.check_updates.isChecked(),
        )
        try:
            if autostart.is_enabled() != self.start_with_windows.isChecked():
                autostart.set_enabled(self.start_with_windows.isChecked())
        except autostart.AutostartError as exc:
            QMessageBox.warning(self, tr("Start with Windows"), tr_message(str(exc)))
        self.load()
        self.status.setText(tr("Settings saved."))
        if self._config.config.language != current_language():
            answer = QMessageBox.question(
                self, tr("Restart FIDM"), tr("The language changes when FIDM restarts. Restart now?"),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes)
            if answer == QMessageBox.StandardButton.Yes:
                self.restartRequested.emit()

    def _browse_ffmpeg(self) -> None:
        start = self.ffmpeg_edit.text() or str(Path.home())
        chosen, _ = QFileDialog.getOpenFileName(self, tr("Choose ffmpeg.exe"), start, "ffmpeg (ffmpeg.exe ffmpeg)")
        if chosen:
            self.ffmpeg_edit.setText(str(Path(chosen)))

    def _refresh_ffmpeg_status(self, *args) -> None:
        found = find_ffmpeg(self.ffmpeg_edit.text())
        if found is not None:
            self.ffmpeg_status.setText(tr("Using {path}. Joins stream videos' picture and sound.", path=found))
        else:
            self.ffmpeg_status.setText(tr(
                "FFmpeg was not found. Stream videos whose picture and sound come separately cannot be "
                "joined without it; install it from ffmpeg.org or choose ffmpeg.exe here."))

    def _refresh_ytdlp_status(self) -> None:
        bundled = ytdlp_update.bundled_version()
        downloaded = ytdlp_update.downloaded_versions(self._paths)
        versions = [v for v in (bundled, *downloaded) if v]
        if not versions:
            self.ytdlp_status.setText(tr("yt-dlp is not installed; YouTube videos cannot be downloaded."))
            return
        newest = max(versions, key=ytdlp_update._version_key)
        self.ytdlp_status.setText(tr("Version {version}", version=newest))

    def _update_ytdlp(self) -> None:
        self.ytdlp_button.setEnabled(False)
        self.ytdlp_status.setText(tr("Checking for a new version…"))
        signals, paths = self._ytdlp_signals, self._paths

        def work() -> None:
            try:
                signals.finished.emit(ytdlp_update.update(paths))
            except ytdlp_update.UpdateError as exc:
                signals.finished.emit({"error": str(exc)})
            except Exception as exc:  # noqa: BLE001 - shown to the user
                signals.finished.emit({"error": f"{type(exc).__name__}: {exc}"})

        threading.Thread(target=work, name="ytdlp-update", daemon=True).start()

    def _ytdlp_finished(self, result: dict) -> None:
        self.ytdlp_button.setEnabled(True)
        if "error" in result:
            self.ytdlp_status.setText(tr_message(result["error"]))
        elif result["updated"]:
            self.ytdlp_status.setText(tr("Updated to {version}. Restart FIDM to use it.",
                                         version=result["version"]))
        else:
            self.ytdlp_status.setText(tr("Version {version} is the newest.", version=result["version"]))

    def _browse(self) -> None:
        start = self.download_dir.text() or str(Path.home())
        chosen = QFileDialog.getExistingDirectory(self, tr("Choose download folder"), start)
        if chosen:
            self.download_dir.setText(str(Path(chosen)))

    def _mark_dirty(self, *args) -> None:
        self._set_dirty(True)
        self.status.setText(tr("Unsaved changes"))

    def _set_dirty(self, dirty: bool) -> None:
        self.save_button.setEnabled(dirty)
        self.revert_button.setEnabled(dirty)


class _UpdateSignals(QObject):
    finished = Signal(dict)
