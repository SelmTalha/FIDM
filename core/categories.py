"""Automatic download categorisation by file extension and MIME type."""

from __future__ import annotations

from pathlib import PurePosixPath

from core.models import Category

_EXTENSIONS: dict[Category, frozenset[str]] = {
    Category.VIDEO: frozenset(
        "mp4 m4v mkv webm mov avi wmv flv mpg mpeg 3gp ts m2ts ogv".split()
    ),
    Category.AUDIO: frozenset("mp3 m4a aac wav flac ogg oga opus wma aiff".split()),
    Category.DOCUMENT: frozenset(
        "pdf doc docx xls xlsx ppt pptx odt ods odp rtf txt csv epub md".split()
    ),
    Category.ARCHIVE: frozenset("zip rar 7z tar gz tgz bz2 xz zst iso cab".split()),
    Category.PROGRAM: frozenset("exe msi msix appx bat cmd apk dmg deb rpm".split()),
    Category.IMAGE: frozenset("jpg jpeg png gif webp bmp tif tiff svg ico heic avif".split()),
}

_MIME_PREFIXES: tuple[tuple[str, Category], ...] = (
    ("video/", Category.VIDEO),
    ("audio/", Category.AUDIO),
    ("image/", Category.IMAGE),
    ("text/", Category.DOCUMENT),
    ("application/pdf", Category.DOCUMENT),
    ("application/zip", Category.ARCHIVE),
    ("application/x-7z", Category.ARCHIVE),
    ("application/x-rar", Category.ARCHIVE),
    ("application/gzip", Category.ARCHIVE),
    ("application/x-msdownload", Category.PROGRAM),
    ("application/x-msi", Category.PROGRAM),
)

# Sub-folder names used when "category folders" is enabled.
CATEGORY_FOLDERS: dict[Category, str] = {
    Category.VIDEO: "Video",
    Category.AUDIO: "Audio",
    Category.DOCUMENT: "Documents",
    Category.ARCHIVE: "Archives",
    Category.PROGRAM: "Programs",
    Category.IMAGE: "Images",
    Category.OTHER: "Other",
}


def extension_of(file_name: str) -> str:
    """Lower-case extension without the dot, or '' (handles '.tar.gz' as 'gz')."""
    return PurePosixPath(file_name).suffix.lower().lstrip(".")


def categorize(file_name: str, mime_type: str | None = None) -> Category:
    """Pick a category from the file extension, falling back to the MIME type."""
    ext = extension_of(file_name)
    for category, extensions in _EXTENSIONS.items():
        if ext in extensions:
            return category
    if mime_type:
        mime = mime_type.split(";", 1)[0].strip().lower()
        for prefix, category in _MIME_PREFIXES:
            if mime.startswith(prefix):
                return category
    return Category.OTHER
