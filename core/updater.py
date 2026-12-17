"""Updating FIDM itself from its GitHub releases.

Asks GitHub for the latest release of SelmTalha/FIDM, and if it is newer than
the running version, downloads its setup (only from GitHub's own hosts, over
HTTPS), checks the file against the release's SHA256SUMS.txt, and starts it
silently over the current installation. The installer closes FIDM, replaces
the program files and starts the new FIDM (``/RELAUNCH=1``). Downloads and
settings in the data folder are not touched.

Only the release information is requested from GitHub; nothing about the
user or their downloads is sent.
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable
from urllib.parse import urlsplit

import httpx

from core import __version__

log = logging.getLogger(__name__)

REPO = "SelmTalha/FIDM"
LATEST_API = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES_PAGE = f"https://github.com/{REPO}/releases/latest"
# Release files are served from github.com, which redirects to these.
ALLOWED_HOSTS = frozenset({
    "api.github.com", "github.com", "objects.githubusercontent.com",
    "release-assets.githubusercontent.com",
})
SETUP_NAME = re.compile(r"^FIDM-Setup-[\w.\-]+\.exe$")
SUMS_NAME = "SHA256SUMS.txt"
MAX_SETUP_BYTES = 400 * 1024 * 1024
TIMEOUT = httpx.Timeout(30.0, connect=10.0)
USER_AGENT = f"FIDM-updater/{__version__}"

# How FIDM was installed decides whether it can update itself.
INSTALL_SETUP = "setup"        # FIDM-Setup-*.exe (has unins000.exe): updates itself
INSTALL_OTHER = "other"        # batch installer or portable folder: download page
INSTALL_SOURCE = "source"      # running from the source code: git pull


class UpdateError(RuntimeError):
    """The update cannot go on; the message is shown to the user."""


@dataclass(frozen=True)
class Release:
    version: str        # "2.5.0"
    tag: str            # "v2.5.0"
    name: str           # "FIDM 2.5.0 LTS"
    notes: str          # Markdown
    published: str      # ISO date
    page_url: str
    setup_name: str | None
    setup_url: str | None
    setup_size: int
    setup_sha256: str | None


def parse_version(text: str) -> tuple[int, ...]:
    """ "v2.5.0" -> (2, 5, 0); anything after the numbers is ignored."""
    match = re.match(r"^\s*v?(\d+(?:\.\d+)*)", text or "")
    if not match:
        return ()
    parts = tuple(int(p) for p in match.group(1).split("."))
    while len(parts) > 1 and parts[-1] == 0:
        parts = parts[:-1]
    return parts


def is_newer(latest: str, current: str = __version__) -> bool:
    return parse_version(latest) > parse_version(current)


def _check_url(url: str) -> str:
    parts = urlsplit(url)
    if parts.scheme != "https" or (parts.hostname or "").lower() not in ALLOWED_HOSTS:
        raise UpdateError(f"Refusing to download from an unexpected address: {parts.hostname or url}")
    return url


def _client() -> httpx.Client:
    # Every request, redirects included, must go to GitHub over HTTPS.
    def check_request(request: httpx.Request) -> None:
        _check_url(str(request.url))

    return httpx.Client(follow_redirects=True, timeout=TIMEOUT,
                        headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"},
                        event_hooks={"request": [check_request]})


def _parse_sums(text: str) -> dict[str, str]:
    sums = {}
    for line in text.splitlines():
        match = re.match(r"^([0-9a-fA-F]{64})\s+\*?(.+?)\s*$", line)
        if match:
            sums[match.group(2)] = match.group(1).lower()
    return sums


def parse_release(data: dict, sums: dict[str, str] | None = None) -> Release:
    tag = str(data.get("tag_name") or "")
    if not parse_version(tag):
        raise UpdateError("GitHub returned a release without a version number.")
    setup = next((a for a in data.get("assets") or []
                  if SETUP_NAME.match(str(a.get("name") or ""))), None)
    sha256 = None
    if setup is not None:
        sha256 = (sums or {}).get(setup["name"])
        digest = str(setup.get("digest") or "")
        if digest.startswith("sha256:"):
            digest = digest.split(":", 1)[1].lower()
            if sha256 and sha256 != digest:
                raise UpdateError("The release's checksums do not agree; the update was not started.")
            sha256 = sha256 or digest
    version = re.match(r"^\s*v?(\d+(?:\.\d+)*)", tag).group(1)
    return Release(
        version=version, tag=tag, name=str(data.get("name") or tag),
        notes=str(data.get("body") or ""), published=str(data.get("published_at") or "")[:10],
        page_url=str(data.get("html_url") or RELEASES_PAGE),
        setup_name=setup["name"] if setup else None,
        setup_url=str(setup.get("browser_download_url")) if setup else None,
        setup_size=int(setup.get("size") or 0) if setup else 0,
        setup_sha256=sha256,
    )


def _latest_from_web(client: httpx.Client) -> Release:
    """Without the API (it allows 60 requests an hour per IP address, which a
    shared connection can use up): github.com/.../releases/latest redirects to
    the latest tag, and the release's SHA256SUMS.txt names its setup."""
    response = client.get(RELEASES_PAGE, headers={"Accept": "text/html"})
    match = re.search(r"/releases/tag/([^/?#]+)$", str(response.url))
    if response.status_code >= 400 or not match:
        raise UpdateError("No release of FIDM was found on GitHub.")
    tag = match.group(1)
    base = f"https://github.com/{REPO}/releases/download/{tag}/"
    reply = client.get(base + SUMS_NAME, headers={"Accept": "application/octet-stream"})
    sums = _parse_sums(reply.text) if reply.status_code < 400 else {}
    setup_name = next((name for name in sums if SETUP_NAME.match(name)), None)
    data = {
        "tag_name": tag, "name": f"FIDM {tag.lstrip('vV')}", "body": "", "published_at": "",
        "html_url": str(response.url),
        "assets": [{"name": setup_name, "size": 0, "browser_download_url": base + setup_name}] if setup_name else [],
    }
    return parse_release(data, sums)


def latest_release() -> Release:
    """The latest published release on GitHub."""
    try:
        with _client() as client:
            response = client.get(LATEST_API)
            if response.status_code == 404:
                raise UpdateError("No release of FIDM was found on GitHub.")
            if response.status_code in (403, 429):
                log.info("GitHub API limit reached; reading the release page instead")
                return _latest_from_web(client)
            response.raise_for_status()
            data = response.json()
            sums: dict[str, str] = {}
            sums_asset = next((a for a in data.get("assets") or [] if a.get("name") == SUMS_NAME), None)
            if sums_asset is not None:
                url = _check_url(str(sums_asset.get("browser_download_url")))
                reply = client.get(url, headers={"Accept": "application/octet-stream"})
                if reply.status_code < 400:
                    sums = _parse_sums(reply.text)
    except httpx.HTTPError as exc:
        raise UpdateError(f"Could not reach GitHub: {exc}") from exc
    except ValueError as exc:
        raise UpdateError("GitHub's answer could not be read.") from exc
    return parse_release(data, sums)


def program_dir() -> Path:
    return Path(sys.executable).resolve().parent


def install_kind(directory: Path | None = None) -> str:
    if not getattr(sys, "frozen", False) and directory is None:
        return INSTALL_SOURCE
    directory = directory or program_dir()
    return INSTALL_SETUP if (directory / "unins000.exe").exists() else INSTALL_OTHER


def installed_for_all_users(directory: Path | None = None) -> bool:
    directory = (directory or program_dir()).resolve()
    for name in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432"):
        root = os.environ.get(name)
        if root:
            try:
                directory.relative_to(Path(root).resolve())
                return True
            except ValueError:
                continue
    return False


def download_setup(release: Release, progress: Callable[[int, int], None] | None = None,
                   cancelled: Callable[[], bool] | None = None,
                   folder: Path | None = None) -> Path:
    """Download and verify the release's setup; returns its path."""
    if not release.setup_url or not release.setup_name:
        raise UpdateError("This release has no setup file.")
    if not release.setup_sha256:
        raise UpdateError("This release has no checksum for its setup; the update was not started.")
    if release.setup_size > MAX_SETUP_BYTES:
        raise UpdateError("The setup file is unexpectedly large; the update was not started.")
    folder = folder or Path(tempfile.gettempdir()) / "FIDM-update"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / release.setup_name
    partial = target.with_name(target.name + ".part")
    digest = hashlib.sha256()
    received = 0
    try:
        with _client() as client, client.stream(
                "GET", _check_url(release.setup_url),
                headers={"Accept": "application/octet-stream"}) as response:
            if response.status_code >= 400:
                raise UpdateError(f"The setup could not be downloaded (HTTP {response.status_code}).")
            total = int(response.headers.get("Content-Length") or release.setup_size or 0)
            with open(partial, "wb") as out:
                for chunk in response.iter_bytes(256 * 1024):
                    if cancelled is not None and cancelled():
                        raise UpdateError("The update was cancelled.")
                    received += len(chunk)
                    if received > MAX_SETUP_BYTES:
                        raise UpdateError("The setup file is unexpectedly large; the update was not started.")
                    digest.update(chunk)
                    out.write(chunk)
                    if progress is not None:
                        progress(received, total)
    except httpx.HTTPError as exc:
        partial.unlink(missing_ok=True)
        raise UpdateError(f"The setup could not be downloaded: {exc}") from exc
    except UpdateError:
        partial.unlink(missing_ok=True)
        raise
    if digest.hexdigest() != release.setup_sha256:
        partial.unlink(missing_ok=True)
        raise UpdateError("The downloaded setup does not match its checksum; it was deleted and not started.")
    partial.replace(target)
    log.info("Downloaded and verified %s (%d bytes)", target.name, received)
    return target


def installer_arguments(all_users: bool) -> list[str]:
    return ["/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS",
            "/ALLUSERS" if all_users else "/CURRENTUSER", "/RELAUNCH=1"]


def start_installer(setup: Path, all_users: bool) -> None:
    """Start the verified setup; FIDM should quit right after."""
    args = installer_arguments(all_users)
    log.info("Starting %s %s", setup.name, " ".join(args))
    if sys.platform != "win32":
        raise UpdateError("Updating is only supported on Windows.")
    import ctypes

    # ShellExecute (not CreateProcess) so Windows can ask for administrator
    # rights when FIDM is installed for all users.
    result = ctypes.windll.shell32.ShellExecuteW(None, "open", str(setup), " ".join(args),
                                                 str(setup.parent), 1)
    if result <= 32:
        raise UpdateError(f"The setup could not be started (error {result}).")
