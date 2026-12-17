"""FIDM's self-updater: versions, the GitHub release, download checks."""

import hashlib

import httpx
import pytest

from core import updater

SETUP = b"MZ fake setup " * 1000
SETUP_SHA = hashlib.sha256(SETUP).hexdigest()


def release_json(digest: str | None = None) -> dict:
    asset = {"name": "FIDM-Setup-2.6.0.exe", "size": len(SETUP),
             "browser_download_url": "https://github.com/SelmTalha/FIDM/releases/download/v2.6.0/FIDM-Setup-2.6.0.exe"}
    if digest:
        asset["digest"] = digest
    return {
        "tag_name": "v2.6.0", "name": "FIDM 2.6.0", "body": "## Notes", "published_at": "2027-01-02T10:00:00Z",
        "html_url": "https://github.com/SelmTalha/FIDM/releases/tag/v2.6.0",
        "assets": [asset, {"name": "SHA256SUMS.txt", "size": 100,
                           "browser_download_url": "https://github.com/SelmTalha/FIDM/releases/download/v2.6.0/SHA256SUMS.txt"}],
    }


@pytest.mark.parametrize("latest,current,newer", [
    ("v2.5.1", "2.5.0", True), ("v2.5.0", "2.5.0", False), ("v2.5", "2.5.0", False),
    ("v10.0.0", "9.9.9", True), ("v0.5.1", "2.5.0", False), ("v2.5.0-rc1", "2.4.9", True), ("nonsense", "2.5.0", False),
])
def test_is_newer(latest, current, newer):
    assert updater.is_newer(latest, current) is newer


def test_parse_release_uses_sums_and_checks_digest():
    sums = {"FIDM-Setup-2.6.0.exe": SETUP_SHA}
    release = updater.parse_release(release_json(f"sha256:{SETUP_SHA}"), sums)
    assert (release.version, release.setup_name, release.setup_sha256) == ("2.6.0", "FIDM-Setup-2.6.0.exe", SETUP_SHA)
    with pytest.raises(updater.UpdateError):
        updater.parse_release(release_json("sha256:" + "0" * 64), sums)


def test_unexpected_hosts_are_refused():
    with pytest.raises(updater.UpdateError):
        updater._check_url("https://evil.example/FIDM-Setup.exe")
    with pytest.raises(updater.UpdateError):
        updater._check_url("http://github.com/SelmTalha/FIDM/x.exe")  # not HTTPS
    assert updater._check_url("https://objects.githubusercontent.com/x")


def _serve(monkeypatch, body: bytes, redirect_to: str | None = None):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "github.com" and redirect_to:
            return httpx.Response(302, headers={"Location": redirect_to})
        return httpx.Response(200, content=body, headers={"Content-Length": str(len(body))})

    real = httpx.Client

    def client(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        return real(*args, **kwargs)

    monkeypatch.setattr(httpx, "Client", client)


def test_download_verifies_checksum(monkeypatch, tmp_path):
    release = updater.parse_release(release_json(), {"FIDM-Setup-2.6.0.exe": SETUP_SHA})
    _serve(monkeypatch, SETUP, redirect_to="https://objects.githubusercontent.com/setup")
    seen = []
    path = updater.download_setup(release, lambda d, t: seen.append((d, t)), folder=tmp_path)
    assert path.read_bytes() == SETUP and seen[-1] == (len(SETUP), len(SETUP))


def test_tampered_download_is_deleted(monkeypatch, tmp_path):
    release = updater.parse_release(release_json(), {"FIDM-Setup-2.6.0.exe": SETUP_SHA})
    _serve(monkeypatch, SETUP + b"!")
    with pytest.raises(updater.UpdateError):
        updater.download_setup(release, folder=tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_redirect_to_other_host_is_refused(monkeypatch, tmp_path):
    release = updater.parse_release(release_json(), {"FIDM-Setup-2.6.0.exe": SETUP_SHA})
    _serve(monkeypatch, SETUP, redirect_to="https://evil.example/setup.exe")
    with pytest.raises(updater.UpdateError):
        updater.download_setup(release, folder=tmp_path)


def test_no_checksum_no_update(tmp_path):
    release = updater.parse_release(release_json(), {})
    with pytest.raises(updater.UpdateError):
        updater.download_setup(release, folder=tmp_path)


def test_install_kind_and_scope(tmp_path, monkeypatch):
    assert updater.install_kind(tmp_path) == updater.INSTALL_OTHER
    (tmp_path / "unins000.exe").write_bytes(b"")
    assert updater.install_kind(tmp_path) == updater.INSTALL_SETUP
    monkeypatch.setenv("ProgramFiles", str(tmp_path))
    assert updater.installed_for_all_users(tmp_path / "FIDM")
    assert "/RELAUNCH=1" in updater.installer_arguments(True) and "/ALLUSERS" in updater.installer_arguments(True)
    assert "/CURRENTUSER" in updater.installer_arguments(False)


def test_falls_back_to_release_page_when_api_is_limited(monkeypatch):
    sums = f"{SETUP_SHA}  FIDM-Setup-2.6.0.exe\n{'1' * 64}  FIDM-Portable.zip\n"

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.url.host == "api.github.com":
            return httpx.Response(403, json={"message": "API rate limit exceeded"})
        if path.endswith("/releases/latest"):
            return httpx.Response(302, headers={"Location": "https://github.com/SelmTalha/FIDM/releases/tag/v2.6.0"})
        if path.endswith("/releases/tag/v2.6.0"):
            return httpx.Response(200, text="<html></html>")
        if path.endswith("/SHA256SUMS.txt"):
            return httpx.Response(200, text=sums)
        return httpx.Response(404)

    real = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda *a, **k: real(*a, **{**k, "transport": httpx.MockTransport(handler)}))
    release = updater.latest_release()
    assert (release.version, release.setup_name, release.setup_sha256) == ("2.6.0", "FIDM-Setup-2.6.0.exe", SETUP_SHA)
    assert release.setup_url == "https://github.com/SelmTalha/FIDM/releases/download/v2.6.0/FIDM-Setup-2.6.0.exe"
