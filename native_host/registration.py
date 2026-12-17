"""Register FIDM's native messaging host with Chrome and Brave (per user).

Chrome and Brave look up hosts in the current user's registry:
  HKCU\\<browser key>\\NativeMessagingHosts\\<HOST_NAME>  =  path to a JSON manifest
The manifest names the program to start and the only extension allowed to
talk to it (allowed_origins). No administrator rights are needed.
"""

from __future__ import annotations

import json
import logging
import sys
from dataclasses import dataclass
from pathlib import Path

from core.paths import AppPaths

log = logging.getLogger(__name__)

HOST_NAME = "com.fidm.native_host"
# Derived from the "key" in browser/chrome/manifest.json (tests check this),
# so the unpacked extension always gets this ID.
EXTENSION_ID = "hohpplbgemajoflieihapmaeaipjmdhg"
ALLOWED_ORIGINS = (f"chrome-extension://{EXTENSION_ID}/",)
FIREFOX_EXTENSION_ID = "fidm@fidm.app"
ALLOWED_EXTENSIONS = (FIREFOX_EXTENSION_ID,)

BROWSERS = {
    "chrome": ("Google Chrome", r"Software\Google\Chrome\NativeMessagingHosts"),
    "brave": ("Brave", r"Software\BraveSoftware\Brave-Browser\NativeMessagingHosts"),
    "edge": ("Microsoft Edge", r"Software\Microsoft\Edge\NativeMessagingHosts"),
    "firefox": ("Mozilla Firefox", r"Software\Mozilla\NativeMessagingHosts"),
}

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def install_dir() -> Path:
    """Folder of FIDM.exe in a build, the project folder when run from source."""
    return Path(sys.executable).resolve().parent if is_frozen() else PROJECT_ROOT


def extension_dir() -> Path:
    if is_frozen():
        return install_dir() / "Chrome Extension"
    return PROJECT_ROOT / "browser" / "chrome"


def firefox_extension_dir() -> Path:
    if is_frozen():
        return install_dir() / "Firefox Extension"
    return PROJECT_ROOT / "browser" / "firefox"


def manifest_path(paths: AppPaths, browser: str = "chrome") -> Path:
    suffix = ".firefox.json" if browser == "firefox" else ".json"
    return paths.root / "native-host" / f"{HOST_NAME}{suffix}"


def _host_program(paths: AppPaths) -> Path:
    if is_frozen():
        return install_dir() / "fidm-host.exe"
    # From source: a small batch file that runs this Python on native_host.host.
    launcher = paths.root / "native-host" / "fidm-host.bat"
    python = Path(sys.executable)
    if python.name.lower() == "pythonw.exe":
        python = python.with_name("python.exe")
    launcher.parent.mkdir(parents=True, exist_ok=True)
    launcher.write_text(
        "@echo off\r\n"
        f'cd /d "{PROJECT_ROOT}"\r\n'
        f'set "FIDM_DATA_DIR={paths.root}"\r\n'
        f'"{python}" -u -m native_host.host %*\r\n',
        encoding="utf-8",
    )
    return launcher


def write_manifest(paths: AppPaths, browser: str = "chrome") -> Path:
    target = manifest_path(paths, browser)
    target.parent.mkdir(parents=True, exist_ok=True)
    manifest: dict = {
        "name": HOST_NAME,
        "description": "FIDM - Free Internet Download Manager",
        "path": str(_host_program(paths)),
        "type": "stdio",
    }
    if browser == "firefox":
        manifest["allowed_extensions"] = list(ALLOWED_EXTENSIONS)
    else:
        manifest["allowed_origins"] = list(ALLOWED_ORIGINS)
    target.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return target


@dataclass(frozen=True)
class BrowserStatus:
    browser: str
    label: str
    registered: bool
    points_here: bool
    program_exists: bool

    @property
    def ok(self) -> bool:
        return self.registered and self.points_here and self.program_exists


def _key_path(browser: str, registry_base: str) -> str:
    return registry_base + BROWSERS[browser][1] + "\\" + HOST_NAME


def install(paths: AppPaths, browsers=tuple(BROWSERS), registry_base: str = "") -> Path:
    import winreg

    chromium_manifest: Path | None = None
    firefox_manifest: Path | None = None
    for browser in browsers:
        if browser == "firefox":
            firefox_manifest = firefox_manifest or write_manifest(paths, "firefox")
            manifest = firefox_manifest
        else:
            chromium_manifest = chromium_manifest or write_manifest(paths, "chrome")
            manifest = chromium_manifest
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _key_path(browser, registry_base)) as key:
            winreg.SetValueEx(key, "", 0, winreg.REG_SZ, str(manifest))
        log.info("Registered the native host for %s", BROWSERS[browser][0])
    return chromium_manifest or firefox_manifest or write_manifest(paths)


def uninstall(paths: AppPaths, browsers=tuple(BROWSERS), registry_base: str = "") -> None:
    import winreg

    for browser in browsers:
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, _key_path(browser, registry_base))
            log.info("Removed the native host registration for %s", BROWSERS[browser][0])
        except FileNotFoundError:
            pass


def status(paths: AppPaths, registry_base: str = "") -> list[BrowserStatus]:
    import winreg

    result = []
    for browser, (label, _) in BROWSERS.items():
        expected = manifest_path(paths, browser)
        registered_path = None
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _key_path(browser, registry_base)) as key:
                registered_path, _ = winreg.QueryValueEx(key, "")
        except OSError:
            pass
        program_ok = False
        if registered_path and Path(registered_path).exists():
            try:
                data = json.loads(Path(registered_path).read_text(encoding="utf-8"))
                allowed_ok = (data.get("allowed_extensions") == list(ALLOWED_EXTENSIONS)
                              if browser == "firefox"
                              else data.get("allowed_origins") == list(ALLOWED_ORIGINS))
                program_ok = Path(data.get("path", "")).exists() and allowed_ok
            except (OSError, ValueError):
                program_ok = False
        points_here = bool(registered_path) and Path(registered_path) == expected
        result.append(BrowserStatus(browser, label, bool(registered_path), points_here, program_ok))
    return result


def repair_if_stale(paths: AppPaths, registry_base: str = "") -> bool:
    """Re-register browsers that were set up before but point to an old place
    (for example after FIDM was moved). Never registers a browser that the
    user did not set up. Returns True when something was repaired."""
    try:
        stale = [s.browser for s in status(paths, registry_base) if s.registered and not s.ok]
        if stale:
            install(paths, tuple(stale), registry_base)
        return bool(stale)
    except OSError:
        log.warning("Could not check the browser integration", exc_info=True)
        return False


def main(argv: list[str] | None = None) -> int:
    """python -m native_host.registration [--uninstall]"""
    argv = sys.argv[1:] if argv is None else argv
    paths = AppPaths.from_environment().ensure()
    if "--uninstall" in argv:
        uninstall(paths)
        print("FIDM's browser integration was removed.")
        return 0
    manifest = install(paths)
    print(f"Registered for Chrome and Brave. Manifest: {manifest}")
    print(f"Now load the extension from: {extension_dir()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
