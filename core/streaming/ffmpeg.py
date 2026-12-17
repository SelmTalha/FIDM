"""Finding and running FFmpeg (joins video and audio, decrypts AES-128 HLS)."""

from __future__ import annotations

import asyncio
import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path

log = logging.getLogger(__name__)

FFMPEG_MISSING = ("FFmpeg is needed to join this video's picture and sound. Install FFmpeg "
                  "(ffmpeg.org) or choose ffmpeg.exe in FIDM's Options.")


def _candidates(configured: str) -> list[Path]:
    exe = "ffmpeg.exe" if sys.platform == "win32" else "ffmpeg"
    found: list[Path] = []
    if configured:
        found.append(Path(configured))
    if getattr(sys, "frozen", False):
        found.append(Path(sys.executable).resolve().parent / "ffmpeg" / exe)
    found.append(Path(__file__).resolve().parents[2] / "ffmpeg" / exe)
    on_path = shutil.which("ffmpeg")
    if on_path:
        found.append(Path(on_path))
    if sys.platform == "win32":
        local = os.environ.get("LOCALAPPDATA", "")
        found += [Path(r"C:\ffmpeg\bin") / exe,
                  Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "ffmpeg" / "bin" / exe,
                  Path(local) / "Microsoft" / "WinGet" / "Links" / exe]
    return found


def find_ffmpeg(configured: str = "") -> Path | None:
    for path in _candidates(configured.strip()):
        if path.is_file():
            return path
    return None


async def run(ffmpeg: Path, args: list[str], timeout: float = 3600) -> None:
    """Run FFmpeg; raises RuntimeError with its last error lines on failure."""
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    command = [str(ffmpeg), "-hide_banner", "-nostdin", "-loglevel", "error", "-y", *args]
    log.debug("Running %s", command)
    process = await asyncio.create_subprocess_exec(
        *command, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE,
        creationflags=flags)
    try:
        _, stderr = await asyncio.wait_for(process.communicate(), timeout)
    except BaseException:
        if process.returncode is None:
            process.kill()
            await process.wait()
        raise
    if process.returncode != 0:
        tail = stderr.decode("utf-8", "replace").strip().splitlines()[-3:]
        raise RuntimeError("FFmpeg could not join the video: " + (" ".join(tail) or f"exit {process.returncode}"))
