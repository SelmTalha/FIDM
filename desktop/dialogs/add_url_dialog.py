"""Dialog for adding a download by URL."""

from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from core.categories import categorize
from core.detection.stream_analyzer import analyze_streams, request_headers
from core.downloader.file_naming import stream_file_name
from core.streaming.manifest import looks_like_manifest
from core.streaming.ytdlp import is_youtube_url
from core.downloader.download_manager import DownloadManager
from core.ipc.protocol import DownloadRequest
from core.downloader.queue_manager import QueueError
from core.models import DownloadItem, Priority
from core.security.download_validator import PathSecurityError, sanitize_filename
from core.security.url_validator import UrlValidationError, is_valid_url, validate_url
from desktop.ui.formatting import human_size
from desktop.ui.theme import Colors
from desktop.ui.win_effects import apply_dark_title_bar
from desktop.i18n import tr, tr_message


class _Analysis(QObject):
    """Reads a stream's quality list on a worker thread."""

    finished = Signal(str, dict)  # url, reply of analyze_streams

    def start(self, url: str, headers: dict[str, str]) -> None:
        def work() -> None:
            try:
                reply = analyze_streams([url], headers)
            except Exception as exc:  # report, never crash the dialog
                reply = {"ok": False, "error": str(exc)}
            self.finished.emit(url, reply)
        threading.Thread(target=work, name="fidm-analyze", daemon=True).start()


class AddUrlDialog(QDialog):
    def __init__(self, manager: DownloadManager, url: str = "", parent: QWidget | None = None,
                 request: DownloadRequest | None = None) -> None:
        super().__init__(parent)
        self._manager = manager
        self._request = request
        if request is not None:
            url = request.url
        self._name_edited = False
        self._folder_edited = False
        self.added_item: DownloadItem | None = None
        self._stream: dict | None = None  # analysis reply for the current URL
        self._analyzing = ""  # URL being analysed
        self._analysis = _Analysis(self)
        self._analysis.finished.connect(self._on_analysis)
        self._analyze_timer = QTimer(self)
        self._analyze_timer.setSingleShot(True)
        self._analyze_timer.setInterval(500)
        self._analyze_timer.timeout.connect(self._analyze_current)

        self.setWindowTitle(tr("Add download"))
        self.setMinimumWidth(600)
        self.setModal(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(14)
        title = QLabel(tr("Add download"))
        title.setObjectName("PageTitle")
        layout.addWidget(title)

        form = QFormLayout()
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(10)

        self.url_edit = QLineEdit()
        self.url_edit.setPlaceholderText("https://example.com/file.zip")
        form.addRow(tr("URL"), self.url_edit)

        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText(tr("Taken from the URL"))
        form.addRow(tr("File name"), self.name_edit)

        self.quality_combo = QComboBox()
        self.quality_combo.setMinimumWidth(220)
        self.quality_status = QLabel("")
        self.quality_status.setObjectName("Muted")
        quality_row = QHBoxLayout()
        quality_row.addWidget(self.quality_combo)
        quality_row.addWidget(self.quality_status, 1)
        self.quality_holder = QWidget()
        self.quality_holder.setLayout(quality_row)
        quality_row.setContentsMargins(0, 0, 0, 0)
        form.addRow(tr("Quality"), self.quality_holder)
        self._quality_label = form.labelForField(self.quality_holder)
        self._set_quality_visible(False)
        self.quality_combo.currentIndexChanged.connect(self._on_quality_changed)

        self.category_label = QLabel("—")
        self.category_label.setObjectName("Muted")
        form.addRow(tr("Category"), self.category_label)

        self.folder_edit = QLineEdit()
        browse = QPushButton(tr("Browse…"))
        browse.clicked.connect(self._browse)
        folder_row = QHBoxLayout()
        folder_row.addWidget(self.folder_edit, 1)
        folder_row.addWidget(browse)
        form.addRow(tr("Save to"), folder_row)

        self.queue_combo = QComboBox()
        for queue in manager.queues():
            self.queue_combo.addItem(tr(queue.name), queue.id)
        form.addRow(tr("Queue"), self.queue_combo)

        self.priority_combo = QComboBox()
        for priority in (Priority.HIGH, Priority.NORMAL, Priority.LOW):
            self.priority_combo.addItem(tr(priority.label), int(priority))
        self.priority_combo.setCurrentIndex(1)
        form.addRow(tr("Priority"), self.priority_combo)
        layout.addLayout(form)

        self.error_label = QLabel("")
        self.error_label.setObjectName("ErrorText")
        self.error_label.setWordWrap(True)
        self.error_label.hide()
        layout.addWidget(self.error_label)

        note_text = tr("The server is contacted when the download starts; size, type and the "
                       "server's file name are checked then.")
        if request is not None:
            template = {"video": "Sent from a video on {page}{size}.",
                        "intercept": "Sent from a download on {page}{size}.",
                        "link": "Sent from a link on {page}{size}."}[request.source]
            page = QUrl(request.page_url).host() if request.page_url else tr("your browser")
            size = f" ({human_size(request.size)})" if request.size else ""
            note_text = tr(template, page=page, size=size) + " " + note_text
        note = QLabel(note_text)
        note.setObjectName("CardHint")
        note.setWordWrap(True)
        layout.addWidget(note)

        buttons = QHBoxLayout()
        buttons.addStretch()
        cancel = QPushButton(tr("Cancel"))
        cancel.clicked.connect(self.reject)
        self.later_button = QPushButton(tr("Download later"))
        self.later_button.setToolTip(tr("Add as paused; resume it whenever you want"))
        self.later_button.clicked.connect(lambda: self._submit(start=False))
        self.add_button = QPushButton(tr("Add to queue"))
        self.add_button.setObjectName("Primary")
        self.add_button.setDefault(True)
        self.add_button.clicked.connect(lambda: self._submit(start=True))
        for button in (cancel, self.later_button, self.add_button):
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            buttons.addWidget(button)
        layout.addLayout(buttons)

        self.url_edit.textChanged.connect(self._on_url_changed)
        self.name_edit.textEdited.connect(self._on_name_edited)
        self.folder_edit.textEdited.connect(lambda _: setattr(self, "_folder_edited", True))

        if not url and request is None:
            clip = QGuiApplication.clipboard().text().strip()
            if is_valid_url(clip):
                url = clip
        self.url_edit.setText(url)
        self._on_url_changed(url)
        self.url_edit.setFocus()
        self.url_edit.selectAll()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        apply_dark_title_bar(self, Colors.WINDOW)

    # -- behaviour ---------------------------------------------------------

    def _on_url_changed(self, text: str) -> None:
        text = text.strip()
        valid = is_valid_url(text)
        self._stream = None
        self.quality_combo.clear()
        stream = valid and self._is_stream(text)
        self._set_quality_visible(stream)
        self._set_buttons(valid and not stream)
        if text and not valid:
            self._show_error(self._url_error(text))
        else:
            self._show_error("")
        if valid and not self._name_edited:
            if self._request is not None and self._request.file_name and text == self._request.url:
                self.name_edit.setText(sanitize_filename(self._request.file_name))
            else:
                self.name_edit.setText(self._manager.suggest_file_name(text))
        if stream:
            self.quality_status.setText(tr("Reading the stream's qualities…"))
            self._analyze_timer.start()
        self._refresh_category()

    # -- streams (HLS / DASH) ----------------------------------------------

    def _is_stream(self, url: str) -> bool:
        request = self._request
        if request is not None and request.stream and url == request.url:
            return True
        return looks_like_manifest(url) or is_youtube_url(url)

    def _set_quality_visible(self, visible: bool) -> None:
        self.quality_holder.setVisible(visible)
        if self._quality_label is not None:
            self._quality_label.setVisible(visible)

    def _set_buttons(self, enabled: bool) -> None:
        self.add_button.setEnabled(enabled)
        self.later_button.setEnabled(enabled)

    def _analyze_current(self) -> None:
        url = self.url_edit.text().strip()
        if not is_valid_url(url) or not self._is_stream(url):
            return
        details = self._browser_details()
        headers = request_headers(details.get("page_url"), details.get("cookies"), details.get("user_agent"))
        self._analyzing = url
        self._analysis.start(url, headers)

    def _on_analysis(self, url: str, reply: dict) -> None:
        if url != self.url_edit.text().strip():
            return  # the URL changed meanwhile
        self._analyzing = ""
        if not reply.get("ok"):
            self.quality_status.setText("")
            self._show_error(tr_message(reply.get("error") or "No video stream was found."))
            return
        self._stream = reply
        if reply.get("title") and not self._name_edited:
            self.name_edit.setText(sanitize_filename(reply["title"]))
        self.quality_combo.blockSignals(True)
        self.quality_combo.clear()
        for quality in reply["qualities"]:
            label = tr(quality["label"]) if quality["id"] in ("audio", "source") else quality["label"]
            if quality.get("size"):
                label += f"   ~{human_size(quality['size'])}"
            self.quality_combo.addItem(label, quality["id"])
        wanted = self._request.quality if self._request is not None and url == self._request.url else None
        index = self.quality_combo.findData(wanted) if wanted else -1
        self.quality_combo.setCurrentIndex(max(index, 0))
        self.quality_combo.blockSignals(False)
        raw_kind = reply.get("stream", "")
        kind = "YouTube" if raw_kind == "ytdlp" else raw_kind.upper()
        self.quality_status.setText(tr("{kind} stream · {count} qualities", kind=kind,
                                       count=len(reply["qualities"])))
        self._on_quality_changed()
        self._set_buttons(self.quality_combo.count() > 0)

    def _on_quality_changed(self, *args) -> None:
        if self._stream is None or self._name_edited:
            return
        name = self.name_edit.text().strip() or "video"
        self.name_edit.setText(stream_file_name(name, self.quality_combo.currentData()))
        self._refresh_category()

    def _on_name_edited(self, text: str) -> None:
        self._name_edited = bool(text.strip())
        self._refresh_category()

    def _refresh_category(self) -> None:
        name = self.name_edit.text().strip()
        if not name:
            self.category_label.setText("—")
            return
        category = categorize(sanitize_filename(name))
        self.category_label.setText(tr(category.label))
        if not self._folder_edited:
            self.folder_edit.setText(str(self._manager.default_dir_for(category)))

    def _browse(self) -> None:
        start = self.folder_edit.text() or str(Path.home())
        chosen = QFileDialog.getExistingDirectory(self, tr("Save downloads to"), start)
        if chosen:
            self.folder_edit.setText(str(Path(chosen)))
            self._folder_edited = True

    @staticmethod
    def _url_error(text: str) -> str:
        try:
            validate_url(text)
        except UrlValidationError as exc:
            return tr_message(str(exc))
        return ""

    def _show_error(self, message: str) -> None:
        self.error_label.setText(message)
        self.error_label.setVisible(bool(message))

    def _browser_details(self) -> dict:
        request = self._request
        if request is None or self.url_edit.text().strip() != request.url:
            return {}
        return {"page_url": request.page_url, "mime_type": request.mime,
                "cookies": request.cookies, "user_agent": request.user_agent}

    def _stream_details(self) -> dict:
        if self._stream is None:
            return {}
        quality_id = self.quality_combo.currentData()
        chosen = next((q for q in self._stream["qualities"] if q["id"] == quality_id), None)
        return {"stream_kind": self._stream["stream"], "stream_quality": quality_id,
                "resolution": chosen["label"] if chosen and chosen.get("height") else None}

    def _submit(self, start: bool) -> None:
        if self._is_stream(self.url_edit.text().strip()) and self._stream is None:
            return  # the quality list is not there yet (the buttons are disabled meanwhile)
        try:
            self.added_item = self._manager.add_download(
                self.url_edit.text(),
                # Only a name the user typed is fixed; otherwise FIDM may use the server's name.
                file_name=self.name_edit.text() if self._name_edited else None,
                suggested_name=None if self._name_edited else self.name_edit.text(),
                save_dir=self.folder_edit.text().strip() or None,
                queue_id=self.queue_combo.currentData(),
                priority=Priority(self.priority_combo.currentData()),
                start=start,
                **self._browser_details(),
                **self._stream_details(),
            )
        except (UrlValidationError, PathSecurityError, QueueError, ValueError) as exc:
            self._show_error(tr_message(str(exc)))
            return
        self.accept()
