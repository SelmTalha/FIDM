"""Build every release file of FIDM in one go.

    python packaging\\build_release.py            everything
    python packaging\\build_release.py --no-setup  skip the Inno Setup installer

Steps (each one prints what it does and stops with a clear message on error):

1. checks the Python packages (installs missing ones from requirements.txt)
2. copies the shared extension code to browser/firefox
3. draws the icons and the dark installer artwork
4. builds dist\\FIDM with PyInstaller (always fresh, never a stale build)
5. adds the Chrome and Firefox extension folders
6. release\\FIDM-Portable.zip       (FIDM folder + Install-FIDM.bat)
7. release\\FIDM-Setup-<version>.exe (dark Inno Setup wizard)
8. release\\Install-FIDM.bat         (downloads the portable zip from GitHub)
9. release\\SHA256SUMS.txt
"""

from __future__ import annotations

import hashlib
import importlib.util
import os
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist" / "FIDM"
RELEASE = ROOT / "release"
BAT = ROOT / "packaging" / "bat"
NEEDED = {"PySide6": "PySide6>=6.6", "httpx": "httpx>=0.27", "yt_dlp": "yt-dlp>=2025.1",
          "PyInstaller": "pyinstaller>=6"}


class BuildError(RuntimeError):
    pass


def step(number: int, text: str) -> None:
    print(f"\n[{number}/9] {text}", flush=True)


def run(args: list[str], **kwargs) -> None:
    print("      > " + " ".join(f'"{a}"' if " " in a else a for a in args), flush=True)
    result = subprocess.run(args, cwd=ROOT, **kwargs)
    if result.returncode != 0:
        raise BuildError(f"{Path(args[0]).name} failed with exit code {result.returncode}.")


def version() -> str:
    sys.path.insert(0, str(ROOT))
    import core
    return core.__version__


def find_iscc() -> Path | None:
    candidates = [shutil.which("ISCC.exe") or ""]
    for base in (os.environ.get("LOCALAPPDATA", ""), os.environ.get("ProgramFiles(x86)", ""),
                 os.environ.get("ProgramFiles", "")):
        if base:
            candidates.append(str(Path(base) / ("Programs" if "Local" in base else "") / "Inno Setup 6" / "ISCC.exe"))
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return Path(candidate)
    return None


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def main(argv: list[str]) -> int:
    make_setup = "--no-setup" not in argv
    started = time.monotonic()
    ver = version()
    print(f"Building FIDM {ver} in {ROOT}")
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", PYTHONUTF8="1")

    step(1, "Checking Python packages")
    missing = [spec for module, spec in NEEDED.items() if importlib.util.find_spec(module) is None]
    if missing:
        run([sys.executable, "-m", "pip", "install", *missing])
    else:
        print("      all present")

    iscc = find_iscc() if make_setup else None
    if make_setup and iscc is None:
        raise BuildError("Inno Setup 6 was not found. Install it (winget install JRSoftware.InnoSetup) "
                         "or run with --no-setup.")

    step(2, "Syncing the Firefox extension with the Chrome extension")
    run([sys.executable, str(ROOT / "packaging" / "sync_extensions.py")], env=env)

    step(3, "Drawing icons and installer artwork")
    run([sys.executable, str(ROOT / "packaging" / "make_icon.py")], env=env)
    run([sys.executable, str(ROOT / "packaging" / "make_installer_art.py")], env=env)

    step(4, "Building dist\\FIDM with PyInstaller (takes a few minutes)")
    work = Path(os.environ.get("TEMP", ROOT / "build")) / "fidm-build"
    run([sys.executable, "-m", "PyInstaller", str(ROOT / "packaging" / "fidm.spec"), "--noconfirm",
         "--clean", "--log-level", "WARN", "--distpath", str(ROOT / "dist"), "--workpath", str(work)], env=env)
    if not (DIST / "FIDM.exe").is_file() or not (DIST / "fidm-host.exe").is_file():
        raise BuildError("PyInstaller finished but FIDM.exe or fidm-host.exe is missing.")

    step(5, "Adding the browser extensions")
    for folder, source in (("Chrome Extension", "chrome"), ("Firefox Extension", "firefox")):
        target = DIST / folder
        shutil.rmtree(target, ignore_errors=True)
        shutil.copytree(ROOT / "browser" / source, target)
        print(f"      {folder}")

    RELEASE.mkdir(exist_ok=True)
    for old in RELEASE.glob("*"):
        if old.is_file() and (old.name.startswith("FIDM-") or old.name in ("Install-FIDM.bat", "SHA256SUMS.txt")):
            old.unlink()

    step(6, "Packing release\\FIDM-Portable.zip")
    portable = RELEASE / "FIDM-Portable.zip"
    with zipfile.ZipFile(portable, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in sorted(DIST.rglob("*")):
            if path.is_file():
                archive.write(path, Path("FIDM") / path.relative_to(DIST))
        archive.write(BAT / "Install-FIDM.bat", "Install-FIDM.bat")
        archive.write(BAT / "Uninstall-FIDM.bat", "Uninstall-FIDM.bat")
        archive.write(ROOT / "LICENSE", "LICENSE.txt")
    print(f"      {portable.stat().st_size / 1e6:.1f} MB")

    step(7, "Building the installer with Inno Setup")
    if iscc is not None:
        run([str(iscc), "/Q", f"/DAppVersion={ver}", str(ROOT / "packaging" / "installer.iss")])
        print(f"      release\\FIDM-Setup-{ver}.exe")
    else:
        print("      skipped (--no-setup)")

    step(8, "Copying release\\Install-FIDM.bat")
    shutil.copy2(BAT / "Install-FIDM.bat", RELEASE / "Install-FIDM.bat")

    step(9, "Writing release\\SHA256SUMS.txt")
    files = sorted(p for p in RELEASE.iterdir() if p.is_file() and p.name != "SHA256SUMS.txt")
    lines = [f"{sha256(p)}  {p.name}" for p in files]
    (RELEASE / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n", encoding="ascii")

    print(f"\nDone in {time.monotonic() - started:.0f} s. Release files in {RELEASE}:")
    for p in sorted(RELEASE.iterdir()):
        print(f"  {p.name:<28} {p.stat().st_size / 1e6:8.1f} MB")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except BuildError as exc:
        print(f"\nBUILD FAILED: {exc}", file=sys.stderr)
        sys.exit(1)
    except KeyboardInterrupt:
        print("\nCancelled.", file=sys.stderr)
        sys.exit(1)
