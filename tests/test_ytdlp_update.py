"""yt-dlp updater: PyPI lookup, checksum check, safe unpacking, version choice."""

from __future__ import annotations

import hashlib
import io
import sys
import zipfile

import httpx
import pytest

from core.paths import AppPaths
from core.streaming import ytdlp_update as up
from core.streaming.ytdlp import format_selector


def _wheel(files: dict[str, str]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, text in files.items():
            archive.writestr(name, text)
    return buffer.getvalue()


GOOD = _wheel({"yt_dlp/__init__.py": "", "yt_dlp/version.py": "__version__ = '2099.01.01'\n",
               "yt_dlp-2099.1.1.dist-info/METADATA": "x"})


def _pypi(wheel: bytes, version: str = "2099.01.01", host: str = "files.pythonhosted.org"):
    digest = hashlib.sha256(wheel).hexdigest()
    url = f"https://{host}/packages/yt_dlp-{version}-py3-none-any.whl"

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "pypi.org":
            return httpx.Response(200, json={"info": {"version": version}, "urls": [
                {"packagetype": "sdist", "filename": "yt_dlp.tar.gz", "url": "https://x/y", "digests": {}},
                {"packagetype": "bdist_wheel", "filename": f"yt_dlp-{version}-py3-none-any.whl",
                 "url": url, "digests": {"sha256": digest}, "size": len(wheel)}]})
        return httpx.Response(200, content=wheel)
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_update_installs_newer_wheel(tmp_path, monkeypatch):
    monkeypatch.setattr(up, "bundled_version", lambda: "2025.01.01")
    paths = AppPaths(tmp_path)
    result = up.update(paths, client=_pypi(GOOD))
    assert result == {"updated": True, "version": "2099.01.01", "previous": "2025.01.01"}
    assert up.downloaded_versions(paths) == ["2099.01.01"]
    assert not (up.components_dir(paths) / "2099.01.01" / "yt_dlp-2099.1.1.dist-info").exists()
    # A second check finds nothing newer.
    assert up.update(paths, client=_pypi(GOOD))["updated"] is False


def test_update_skips_when_bundled_is_newest(tmp_path, monkeypatch):
    monkeypatch.setattr(up, "bundled_version", lambda: "2100.01.01")
    assert up.update(AppPaths(tmp_path), client=_pypi(GOOD))["updated"] is False
    assert up.downloaded_versions(AppPaths(tmp_path)) == []


def test_checksum_mismatch_changes_nothing(tmp_path):
    with pytest.raises(up.UpdateError, match="checksum"):
        up.install_wheel(GOOD, "2099.01.01", "0" * 64, AppPaths(tmp_path))
    assert up.downloaded_versions(AppPaths(tmp_path)) == []


def test_unsafe_or_foreign_packages_are_refused(tmp_path):
    evil = _wheel({"yt_dlp/__init__.py": "", "yt_dlp/../../escape.py": "x"})
    with pytest.raises(up.UpdateError):
        up.install_wheel(evil, "2099.01.01", hashlib.sha256(evil).hexdigest(), AppPaths(tmp_path))
    assert not (tmp_path / "escape.py").exists()
    other = _wheel({"something/__init__.py": ""})
    with pytest.raises(up.UpdateError, match="not a yt-dlp"):
        up.install_wheel(other, "2099.01.01", hashlib.sha256(other).hexdigest(), AppPaths(tmp_path))


def test_download_address_must_be_pypi_files(tmp_path, monkeypatch):
    monkeypatch.setattr(up, "bundled_version", lambda: None)
    with pytest.raises(up.UpdateError, match="unexpected download address"):
        up.update(AppPaths(tmp_path), client=_pypi(GOOD, host="evil.example"))


def test_activate_prefers_newest_copy(tmp_path, monkeypatch):
    paths = AppPaths(tmp_path)
    up.install_wheel(GOOD, "2099.01.01", hashlib.sha256(GOOD).hexdigest(), paths)
    monkeypatch.setattr(sys, "path", list(sys.path))
    monkeypatch.delitem(sys.modules, "yt_dlp", raising=False)
    monkeypatch.setattr(up, "bundled_version", lambda: "2100.01.01")
    assert up.activate(paths) is None  # bundled is newer
    monkeypatch.setattr(up, "bundled_version", lambda: "2025.01.01")
    assert up.activate(paths) == "2099.01.01"
    assert sys.path[0].endswith("2099.01.01")


def test_old_copies_are_pruned(tmp_path, monkeypatch):
    paths = AppPaths(tmp_path)
    for version in ("2090.01.01", "2091.01.01", "2092.01.01"):
        up.install_wheel(GOOD, version, hashlib.sha256(GOOD).hexdigest(), paths)
    assert up.downloaded_versions(paths) == ["2091.01.01", "2092.01.01"]


def test_format_selector_takes_exact_height_and_prefers_h264():
    selector = format_selector("2160p", True)
    first = selector.split("/")[0]
    assert "height=2160" in first and "avc1" in first
    assert selector.index("height=2160") < selector.index("height<=2160")
