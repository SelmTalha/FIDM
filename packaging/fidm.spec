# PyInstaller build description for FIDM.
# Build with packaging\build.bat (or: python -m PyInstaller packaging/fidm.spec).
# Result: dist\FIDM\FIDM.exe (the app), dist\FIDM\fidm-host.exe (the native
# messaging host the browser starts) and their support files in _internal.
# build.bat then copies the browser extension to dist\FIDM\Chrome Extension.

from pathlib import Path

ROOT = Path(SPECPATH).parent
ICON = str(ROOT / "assets" / "fidm.ico")

gui = Analysis(
    [str(ROOT / "desktop" / "main.py")],
    pathex=[str(ROOT)],
    datas=[(str(ROOT / "assets"), "assets")],
    excludes=["pytest", "tkinter", "unittest", "pydoc", "PySide6.QtWebEngineCore",
              "PySide6.QtWebEngineWidgets", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.Qt3DCore"],
    noarchive=False,
)
gui_pyz = PYZ(gui.pure)
gui_exe = EXE(
    gui_pyz, gui.scripts, [],
    exclude_binaries=True,
    name="FIDM",
    icon=ICON,
    console=False,
    version=str(ROOT / "packaging" / "version_info.txt"),
)

host = Analysis(
    [str(ROOT / "native_host" / "host.py")],
    pathex=[str(ROOT)],
    excludes=["PySide6", "pytest", "tkinter", "unittest", "pydoc", "httpx"],
)
host_pyz = PYZ(host.pure)
host_exe = EXE(
    host_pyz, host.scripts, [],
    exclude_binaries=True,
    name="fidm-host",
    icon=ICON,
    console=True,  # browsers talk to native hosts over stdin/stdout
    version=str(ROOT / "packaging" / "version_info.txt"),
)

COLLECT(gui_exe, gui.binaries, gui.datas, host_exe, host.binaries, host.datas, name="FIDM")
