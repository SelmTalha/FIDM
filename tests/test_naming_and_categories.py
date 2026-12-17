from __future__ import annotations

import pytest

from core.categories import categorize
from core.downloader.file_naming import ensure_extension, filename_from_url, unique_filename
from core.models import Category


@pytest.mark.parametrize("url, expected", [
    ("https://example.com/files/report.pdf", "report.pdf"),
    ("https://example.com/files/My%20Movie%20%282024%29.mkv", "My Movie (2024).mkv"),
    ("https://example.com/dl/a%2F..%2F..%2Fevil.exe", "evil.exe"),
    ("https://cdn.example.com/", "cdn_example_com"),
    ("https://example.com/download?id=5", "download"),
])
def test_filename_from_url(url, expected):
    assert filename_from_url(url) == expected


def test_ensure_extension():
    assert ensure_extension("video", "video/mp4") == "video.mp4"
    assert ensure_extension("video.webm", "video/mp4") == "video.webm"
    assert ensure_extension("blob", None) == "blob"


def test_unique_filename_on_disk_and_reserved(tmp_path):
    (tmp_path / "a.zip").write_text("x")
    assert unique_filename(tmp_path, "b.zip") == "b.zip"
    assert unique_filename(tmp_path, "a.zip") == "a (1).zip"
    assert unique_filename(tmp_path, "A.ZIP", taken={"a (1).zip"}) == "A (2).ZIP"
    assert unique_filename(tmp_path, "c.zip", taken={"C.zip"}) == "c (1).zip"


@pytest.mark.parametrize("name, mime, expected", [
    ("clip.MP4", None, Category.VIDEO),
    ("song.flac", None, Category.AUDIO),
    ("paper.pdf", None, Category.DOCUMENT),
    ("backup.tar.gz", None, Category.ARCHIVE),
    ("setup.msi", None, Category.PROGRAM),
    ("photo.webp", None, Category.IMAGE),
    ("stream", "video/webm; codecs=vp9", Category.VIDEO),
    ("blob", "application/octet-stream", Category.OTHER),
    ("noext", None, Category.OTHER),
])
def test_categorize(name, mime, expected):
    assert categorize(name, mime) is expected
