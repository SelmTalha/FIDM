from __future__ import annotations

import pytest

from core.security.download_validator import (
    MAX_FILE_NAME_LENGTH,
    PathSecurityError,
    safe_target_path,
    sanitize_filename,
    validate_save_dir,
)
from core.security.url_validator import UrlValidationError, is_valid_url, validate_url


class TestUrlValidator:
    @pytest.mark.parametrize("url, expected", [
        ("https://example.com/file.zip", "https://example.com/file.zip"),
        ("  HTTPS://Example.COM/a/B.mp4?x=1#frag ", "https://example.com/a/B.mp4?x=1"),
        ("http://example.com", "http://example.com/"),
        ("http://example.com:8080/x", "http://example.com:8080/x"),
        ("http://[::1]:8000/x", "http://[::1]:8000/x"),
    ])
    def test_accepts_and_normalises(self, url, expected):
        assert validate_url(url) == expected

    @pytest.mark.parametrize("url", [
        "", "   ", "example.com/file.zip", "ftp://example.com/file", "file:///C:/Windows/win.ini",
        "javascript:alert(1)", "https://user:pass@example.com/x", "https:///nohost",
        "https://example.com/a b", "https://example.com:99999/", "https://exa\x00mple.com/",
        "https://example.com/" + "a" * 9000,
    ])
    def test_rejects(self, url):
        with pytest.raises(UrlValidationError):
            validate_url(url)
        assert not is_valid_url(url)

    def test_rejects_non_string(self):
        with pytest.raises(UrlValidationError):
            validate_url(None)  # type: ignore[arg-type]


class TestSanitizeFilename:
    @pytest.mark.parametrize("raw, expected", [
        ("movie.mp4", "movie.mp4"),
        ('a<b>c:d"e/f\\g|h?i*j.txt', "a_b_c_d_e_f_g_h_i_j.txt"),
        ("../../etc/passwd", "_.._etc_passwd"),
        ("..", "download"),
        ("   ", "download"),
        ("name. . ", "name"),
        ("CON.txt", "_CON.txt"),
        ("lpt1", "_lpt1"),
        ("tab\tname.bin", "tab_name.bin"),
    ])
    def test_cases(self, raw, expected):
        assert sanitize_filename(raw) == expected

    def test_length_limit_keeps_extension(self):
        name = sanitize_filename("x" * 500 + ".mp4")
        assert len(name) <= MAX_FILE_NAME_LENGTH
        assert name.endswith(".mp4")


class TestPaths:
    def test_relative_folder_rejected(self):
        with pytest.raises(PathSecurityError):
            validate_save_dir("relative/folder")

    def test_file_as_folder_rejected(self, tmp_path):
        f = tmp_path / "file.txt"
        f.write_text("x")
        with pytest.raises(PathSecurityError):
            validate_save_dir(f)

    def test_safe_target_inside_folder(self, tmp_path):
        assert safe_target_path(tmp_path, "a.zip") == (tmp_path / "a.zip").resolve()

    @pytest.mark.parametrize("name", ["../a.zip", "sub/a.zip", "..\\a.zip", "CON"])
    def test_traversal_rejected(self, tmp_path, name):
        with pytest.raises(PathSecurityError):
            safe_target_path(tmp_path, name)
