"""Application bootstrap: wires configuration, storage, core and UI together."""

from __future__ import annotations

import logging
import os
import sys
import traceback
from pathlib import Path

from PySide6.QtCore import QLibraryInfo, QLocale, Qt, QTimer, QTranslator
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMessageBox

from core import __version__
from core import autostart
from core.config import ConfigManager
from core.downloader.download_manager import DownloadManager
from core.downloader.http_engine import HttpEngine
from core.logging_setup import configure_logging, set_log_level
from core.paths import ENV_DATA_DIR, AppPaths
from core.scheduler import ScheduleManager
from core.storage.database import Database, DatabaseError
from core.ipc.channel import IpcUnavailable, send_request
from desktop.bridge import ManagerBridge
from desktop.browser_link import BrowserLink
from desktop.i18n import set_language, tr
from desktop.tray import TrayIcon
from desktop.ui.main_window import MainWindow
from desktop.ui.theme import apply_theme

log = logging.getLogger(__name__)

ASSETS = Path(__file__).resolve().parent.parent / "assets"
APP_USER_MODEL_ID = "FIDM.FreeInternetDownloadManager"


def _set_windows_app_id() -> None:
    """Give FIDM its own taskbar identity instead of python.exe's."""
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
        except Exception:
            log.debug("Could not set AppUserModelID", exc_info=True)


def _install_excepthook() -> None:
    def hook(exc_type, exc, tb):
        log.critical("Unhandled exception:\n%s", "".join(traceback.format_exception(exc_type, exc, tb)))
        if QApplication.instance() is not None:
            QMessageBox.critical(None, tr("FIDM — unexpected error"),
                                 f"{exc_type.__name__}: {exc}\n\n" + tr("Details were written to the log file."))
    sys.excepthook = hook


def _install_qt_translations(app: QApplication, code: str) -> list[QTranslator]:
    """Qt's own texts (Yes / No / Cancel buttons, file dialogs) in the chosen language."""
    if code == "en":
        return []
    folder = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
    loaded = []
    for name in ("qtbase", "qt"):
        translator = QTranslator(app)
        if translator.load(QLocale(code), name, "_", folder):
            app.installTranslator(translator)
            loaded.append(translator)
    if not loaded:
        log.info("Qt's own %s translations were not found in %s", code, folder)
    return loaded


def _start_new_instance() -> None:
    """Start FIDM again (after a language change); this process is exiting."""
    import subprocess

    from native_host.host import app_command

    command, folder = app_command()
    flags = subprocess.DETACHED_PROCESS if sys.platform == "win32" else 0
    try:
        subprocess.Popen(command, cwd=folder, close_fds=True, creationflags=flags)
        log.info("Restarting FIDM")
    except OSError:
        log.exception("Could not restart FIDM")


SETUP_FLAGS = ("--register-browser", "--unregister", "--enable-autostart")


def _setup_command(paths: AppPaths, flag: str) -> int:
    """Run by the installer / uninstaller (no window): set up or clean up
    this user's browser integration and Windows startup entry."""
    from native_host import registration
    try:
        if flag == "--register-browser":
            registration.install(paths)
        elif flag == "--enable-autostart":
            autostart.set_enabled(True)
            ConfigManager(paths.config_file).update(start_with_windows=True)
        else:
            registration.uninstall(paths)
            autostart.set_enabled(False)
        log.info("Setup step %s done", flag)
        return 0
    except OSError:
        log.exception("Setup step %s failed", flag)
        return 1


def run(argv: list[str] | None = None) -> int:
    argv = sys.argv if argv is None else argv
    paths = AppPaths.from_environment().ensure()
    config = ConfigManager(paths.config_file)
    log_file = configure_logging(paths.log_dir, config.config.log_level)
    setup_flag = next((a for a in argv[1:] if a in SETUP_FLAGS), None)
    if setup_flag:
        return _setup_command(paths, setup_flag)
    config.add_listener(lambda old, new: set_log_level(new.log_level) if old.log_level != new.log_level else None)
    # Only one FIDM per data folder: a second start shows the running window.
    try:
        if send_request(paths, {"type": "open"}, timeout=3).get("ok"):
            log.info("FIDM is already running; showed its window")
            return 0
    except IpcUnavailable:
        pass
    log.info("Starting FIDM %s (data folder: %s, log: %s)", __version__, paths.root, log_file)
    _install_excepthook()
    _set_windows_app_id()

    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(argv)
    app.setApplicationName("FIDM")
    app.setApplicationVersion(__version__)
    app.setOrganizationName("FIDM")
    icon_path = ASSETS / "fidm.svg"
    if icon_path.exists():
        app.setWindowIcon(QIcon(str(icon_path)))
    apply_theme(app)
    set_language(config.config.language)
    translators = _install_qt_translations(app, config.config.language)  # noqa: F841 (kept alive)

    try:
        db = Database(paths.database_file)
    except DatabaseError as exc:
        log.critical("%s", exc)
        QMessageBox.critical(None, "FIDM", tr("The download database could not be opened.") + f"\n\n{exc}")
        return 1

    engine = HttpEngine(config)
    manager = DownloadManager(db, config, engine)
    scheduler = ScheduleManager(paths.root / "schedules.json", manager)
    bridge = ManagerBridge(manager)
    window = MainWindow(manager, config, paths, bridge, scheduler=scheduler)
    scheduler_timer = QTimer(app)
    scheduler_timer.timeout.connect(scheduler.tick)
    scheduler_timer.start(15000)
    restart = []
    window.restartRequested.connect(lambda: (restart.append(True), window.quit_app()))

    # The tray icon keeps FIDM running with its window closed, so the browser
    # extension always finds it; "Exit FIDM" in its menu really quits.
    tray = None
    if TrayIcon.available():
        tray = TrayIcon(app.windowIcon(), app)
        tray.openRequested.connect(window.bring_to_front)
        tray.addUrlRequested.connect(lambda: (window.bring_to_front(), window.add_url("")))
        tray.pauseAllRequested.connect(manager.pause_all)
        tray.quitRequested.connect(window.quit_app)
        tray.show()
        window.set_tray(tray)
        app.setQuitOnLastWindowClosed(False)
        tray_timer = QTimer(app)
        tray_timer.timeout.connect(lambda: tray.set_status(manager.stats().active_downloads))
        tray_timer.start(2000)
    else:
        log.info("No notification area available; closing the window quits FIDM")
    background = autostart.BACKGROUND_FLAG in argv[1:]
    if background and tray is not None:
        log.info("Started in the background (notification area)")
    else:
        window.show()

    link = BrowserLink(paths)
    link.downloadRequested.connect(window.handle_browser_request)
    link.activateRequested.connect(window.bring_to_front)
    link.start()
    # A run with its own data folder (tests, a portable copy) never takes over
    # the browser registration of the normal FIDM.
    if sys.platform == "win32" and not os.environ.get(ENV_DATA_DIR):
        from native_host.registration import repair_if_stale
        if repair_if_stale(paths):
            log.info("Updated the browser integration to this FIDM location")
        try:
            if autostart.repair_if_moved():
                log.info("Updated the Windows startup entry to this FIDM location")
        except autostart.AutostartError as exc:
            log.warning("%s", exc)
    # A newer FIDM on GitHub is offered at the top of the window (Options →
    # Advanced → Updates turns this off). Only the release list is requested.
    update_signals = None
    if config.config.check_updates and not os.environ.get(ENV_DATA_DIR):
        from core import updater
        from desktop.dialogs.update_dialog import UpdateSignals, check_in_background

        update_signals = UpdateSignals(app)

        def update_checked(result) -> None:
            if isinstance(result, str):
                log.info("Update check: %s", result)
            elif updater.is_newer(result.version):
                log.info("FIDM %s is available on GitHub", result.version)
                window.show_update_available(result)

        update_signals.checked.connect(update_checked)
        QTimer.singleShot(8000, lambda: check_in_background(update_signals))
    # Downloads that were running at the last exit continue automatically.
    manager.start_queued()

    try:
        return app.exec()
    finally:
        log.info("Shutting down")
        link.close()
        if tray is not None:
            tray.hide()
        bridge.detach()
        engine.close()  # stops transfers and saves their resume state
        db.close()
        if restart:
            _start_new_instance()
