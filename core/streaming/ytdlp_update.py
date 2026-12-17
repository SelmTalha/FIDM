"""Keeping yt-dlp current without reinstalling FIDM.

YouTube changes often and yt-dlp follows with frequent releases. FIDM ships
with a yt-dlp copy (in the installer, or from pip when run from source); the
user can fetch a newer one from PyPI with **Options → Advanced → Update
yt-dlp**. The official wheel (pure Python) is downloaded, checked against the
SHA-256 that PyPI publishes, and unpacked into
``%APPDATA%\\FIDM\\components\\yt-dlp\\<version>``. At the next import FIDM
uses the newest copy, whichever of the bundled or downloaded one that is.

Nothing is contacted except pypi.org / files.pythonhosted.org, and only when
the user asks.
"""

from __future__ import annotations

import hashlib
import io
import logging
import re
import shutil
import sys
import zipfile
from dataclasses import dataclass
from pathlib import Path

import httpx

from core.paths import AppPaths

log = logging.getLogger(__name__)

PYPI_URL = "https://pypi.org/pypi/yt-dlp/json"
_ALLOWED_HOSTS = ("files.pythonhosted.org",)
_VERSION = re.compile(r"^\d{4}\.\d{1,2}\.\d{1,2}(\.\d+)?$")
_MAX_WHEEL = 40 * 1024 * 1024


class UpdateError(RuntimeError):
    """The update could not be done; the message is shown to the user."""


def components_dir(paths: AppPaths | None = None) -> Path:
    paths = paths or AppPaths.from_environment()
    return paths.root / "components" / "yt-dlp"


def _version_key(version: str) -> tuple[int, ...]:
    return tuple(int(p) for p in version.split(".") if p.isdigit())


def downloaded_versions(paths: AppPaths | None = None) -> list[str]:
    folder = components_dir(paths)
    if not folder.is_dir():
        return []
    found = [p.name for p in folder.iterdir()
             if p.is_dir() and _VERSION.match(p.name) and (p / "yt_dlp" / "__init__.py").is_file()]
    return sorted(found, key=_version_key)


def bundled_version() -> str | None:
    """Version of the yt-dlp that came with FIDM (ignores downloaded copies)."""
    try:
        from importlib.metadata import version
        return version("yt-dlp")
    except Exception:
        pass
    try:  # frozen builds have no package metadata
        spec_paths = [p for p in sys.path if "components" not in p]
        import importlib.util
        spec = importlib.util.find_spec("yt_dlp.version")
        if spec and spec.origin and any(spec.origin.startswith(p) for p in spec_paths):
            text = Path(spec.origin).read_text(encoding="utf-8")
            match = re.search(r"__version__\s*=\s*'([^']+)'", text)
            return match.group(1) if match else None
    except Exception:
        pass
    return None


def activate(paths: AppPaths | None = None) -> str | None:
    """Put the newest downloaded yt-dlp first on sys.path (before it is imported).

    Returns the version activated, or None when the bundled copy is used.
    """
    if "yt_dlp" in sys.modules:
        return None
    versions = downloaded_versions(paths)
    if not versions:
        return None
    newest = versions[-1]
    bundled = bundled_version()
    if bundled and _version_key(bundled) >= _version_key(newest):
        return None
    folder = str(components_dir(paths) / newest)
    if folder not in sys.path:
        sys.path.insert(0, folder)
    log.info("Using downloaded yt-dlp %s", newest)
    return newest


def current_version() -> str | None:
    """The yt-dlp version FIDM uses now (imports it if needed)."""
    try:
        activate()
        import yt_dlp.version
        return yt_dlp.version.__version__
    except Exception:
        return None


@dataclass(frozen=True)
class Release:
    version: str
    url: str
    sha256: str
    size: int


def latest_release(client: httpx.Client) -> Release:
    try:
        response = client.get(PYPI_URL)
        response.raise_for_status()
        data = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise UpdateError(f"Could not reach PyPI: {exc}") from exc
    version = str(data.get("info", {}).get("version", ""))
    if not _VERSION.match(version):
        raise UpdateError("PyPI returned an unexpected yt-dlp version.")
    for entry in data.get("urls", []):
        name = entry.get("filename", "")
        if entry.get("packagetype") == "bdist_wheel" and name.endswith("py3-none-any.whl"):
            url = entry.get("url", "")
            if httpx.URL(url).host not in _ALLOWED_HOSTS or httpx.URL(url).scheme != "https":
                raise UpdateError("PyPI returned an unexpected download address.")
            digest = entry.get("digests", {}).get("sha256", "")
            if not re.fullmatch(r"[0-9a-f]{64}", digest):
                raise UpdateError("PyPI did not publish a checksum for yt-dlp.")
            return Release(version, url, digest, int(entry.get("size") or 0))
    raise UpdateError("No yt-dlp wheel was found on PyPI.")


def install_wheel(data: bytes, version: str, sha256: str, paths: AppPaths | None = None) -> Path:
    if hashlib.sha256(data).hexdigest() != sha256:
        raise UpdateError("The downloaded yt-dlp did not match its checksum; nothing was changed.")
    base = components_dir(paths)
    target = base / version
    staging = base / f".{version}.tmp"
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True)
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as wheel:
            for member in wheel.infolist():
                name = member.filename
                if not name.startswith("yt_dlp/") or member.is_dir():
                    continue
                destination = (staging / name).resolve()
                if staging.resolve() not in destination.parents:
                    raise UpdateError("The yt-dlp package contains an unsafe path.")
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(wheel.read(member))
        if not (staging / "yt_dlp" / "__init__.py").is_file():
            raise UpdateError("The downloaded file is not a yt-dlp package.")
        shutil.rmtree(target, ignore_errors=True)
        staging.rename(target)
    except zipfile.BadZipFile as exc:
        raise UpdateError("The downloaded yt-dlp package is damaged.") from exc
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    # Keep the two newest copies.
    for old in downloaded_versions(paths)[:-2]:
        shutil.rmtree(base / old, ignore_errors=True)
    return target


def update(paths: AppPaths | None = None, client: httpx.Client | None = None) -> dict:
    """Fetch the newest yt-dlp when it is newer than the one in use.

    Returns ``{"updated": bool, "version": str, "previous": str | None}``.
    Blocking: call it off the GUI thread.
    """
    own = client is None
    client = client or httpx.Client(follow_redirects=True, timeout=60)
    try:
        release = latest_release(client)
        installed = [v for v in (bundled_version(), *downloaded_versions(paths)) if v]
        best = max(installed, key=_version_key, default=None)
        if best and _version_key(best) >= _version_key(release.version):
            return {"updated": False, "version": best, "previous": best}
        try:
            response = client.get(release.url)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise UpdateError(f"Downloading yt-dlp failed: {exc}") from exc
        if len(response.content) > _MAX_WHEEL:
            raise UpdateError("The yt-dlp download is unexpectedly large.")
        install_wheel(response.content, release.version, release.sha256, paths)
        log.info("Downloaded yt-dlp %s (was %s)", release.version, best)
        return {"updated": True, "version": release.version, "previous": best}
    finally:
        if own:
            client.close()

