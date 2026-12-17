"""FIDM desktop entry point.

Run from the project folder with either of:
    python -m desktop.main
    python desktop/main.py
"""

from __future__ import annotations

import sys
from pathlib import Path

if __package__ in (None, ""):
    # Started as a script: make the project root importable.
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from desktop.application import run  # noqa: E402

if __name__ == "__main__":
    sys.exit(run())
