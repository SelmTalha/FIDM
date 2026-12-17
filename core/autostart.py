"""Start FIDM with Windows (per user, no admin rights).

Writes one value under ``HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run``.
FIDM then starts hidden in the notification area (``--background``), so the
browser extension finds it running from the first download on.
"""

from __future__ import annotations

import logging
import subprocess
import sys
from pathlib import Path

log = logging.getLogger(__name__)

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "FIDM"
BACKGROUND_FLAG = "--background"


class AutostartError(OSError):
    pass


def startup_command() -> str:
    """The command line Windows runs at sign-in."""
    if getattr(sys, "frozen", False):
        args = [str(Path(sys.executable).resolve()), BACKGROUND_FLAG]
    else:
        pythonw = Path(sys.executable).with_name("pythonw.exe")
        python = pythonw if pythonw.exists() else Path(sys.executable)
        script = Path(__file__).resolve().parents[1] / "desktop" / "main.py"
        args = [str(python), str(script), BACKGROUND_FLAG]
    return subprocess.list2cmdline(args)


def is_enabled(registry_base: str = "") -> bool:
    return current_command(registry_base) is not None


def current_command(registry_base: str = "") -> str | None:
    if sys.platform != "win32":
        return None
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, registry_base + RUN_KEY) as key:
            value, _ = winreg.QueryValueEx(key, VALUE_NAME)
            return str(value)
    except OSError:
        return None


def set_enabled(enabled: bool, registry_base: str = "") -> None:
    """Turn starting with Windows on or off; raises AutostartError on failure."""
    if sys.platform != "win32":
        if enabled:
            raise AutostartError("Starting with the system is only supported on Windows.")
        return
    import winreg
    try:
        if enabled:
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, registry_base + RUN_KEY) as key:
                winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, startup_command())
            log.info("FIDM will start with Windows")
        else:
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, registry_base + RUN_KEY, 0,
                                    winreg.KEY_SET_VALUE) as key:
                    winreg.DeleteValue(key, VALUE_NAME)
                log.info("FIDM will no longer start with Windows")
            except FileNotFoundError:
                pass
    except OSError as exc:
        raise AutostartError(f"Could not change the Windows startup setting: {exc}") from exc


def repair_if_moved(registry_base: str = "") -> bool:
    """If FIDM starts with Windows but from an old location, point it here."""
    current = current_command(registry_base)
    if current is None or current == startup_command():
        return False
    set_enabled(True, registry_base)
    return True
