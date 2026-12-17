"""Opening folders and files in Windows Explorer."""

from __future__ import annotations

import logging
import os
import subprocess
import sys
from pathlib import Path

log = logging.getLogger(__name__)


def reveal_in_explorer(path: Path) -> bool:
    """Show ``path`` in Explorer: select the file if it exists, else open its
    nearest existing folder. Returns False if nothing could be shown."""
    if sys.platform != "win32":
        return False
    try:
        if path.is_file():
            subprocess.Popen(["explorer", "/select,", str(path)])
            return True
        folder = path if path.is_dir() else path.parent
        if folder.is_dir():
            os.startfile(str(folder))  # noqa: S606 - opens a local folder chosen by FIDM
            return True
    except OSError:
        log.exception("Could not open %s in Explorer", path)
    return False
