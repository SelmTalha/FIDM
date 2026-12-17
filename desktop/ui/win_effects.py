"""Windows 11 window-frame integration (dark title bar matching the theme)."""

from __future__ import annotations

import ctypes
import logging
import sys

from PySide6.QtWidgets import QWidget

log = logging.getLogger(__name__)

_DWMWA_USE_IMMERSIVE_DARK_MODE = 20
_DWMWA_CAPTION_COLOR = 35  # Windows 11 build 22000+


def apply_dark_title_bar(widget: QWidget, caption_hex: str | None = None) -> None:
    """Ask DWM for a dark title bar; silently does nothing off Windows."""
    if sys.platform != "win32":
        return
    try:
        hwnd = int(widget.winId())
        dwm = ctypes.windll.dwmapi
        enabled = ctypes.c_int(1)
        dwm.DwmSetWindowAttribute(hwnd, _DWMWA_USE_IMMERSIVE_DARK_MODE,
                                  ctypes.byref(enabled), ctypes.sizeof(enabled))
        if caption_hex:
            r, g, b = (int(caption_hex.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
            colorref = ctypes.c_uint(r | (g << 8) | (b << 16))  # COLORREF is 0x00BBGGRR
            dwm.DwmSetWindowAttribute(hwnd, _DWMWA_CAPTION_COLOR,
                                      ctypes.byref(colorref), ctypes.sizeof(colorref))
    except Exception:  # cosmetic only
        log.debug("Dark title bar not applied", exc_info=True)
