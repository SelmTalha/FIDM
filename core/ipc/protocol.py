"""Validation of requests coming from the browser extension.

The same checks run in the native host (before FIDM is started) and in the
app (before anything is shown). Only known fields are kept; everything is
length-limited; URLs must pass core.security.url_validator.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass

from core.security.url_validator import UrlValidationError, is_valid_url, validate_url

REQUEST_TYPES = frozenset({"ping", "download", "open", "analyze"})
SOURCES = frozenset({"video", "link", "intercept"})

_LIMITS = {"url": 8192, "page_url": 8192, "file_name": 400, "mime": 200,
           "cookies": 16384, "user_agent": 512, "title": 400, "quality": 40, "stream": 8}
STREAM_KINDS = ("hls", "dash", "ytdlp")
MAX_ANALYZE_URLS = 8
_QUALITY = re.compile(r"^[A-Za-z0-9_.-]+$")


class ProtocolError(ValueError):
    """The request is malformed; the message is safe to show to the user."""


@dataclass(frozen=True)
class DownloadRequest:
    url: str
    source: str = "link"
    page_url: str | None = None
    file_name: str | None = None
    mime: str | None = None
    cookies: str | None = None
    user_agent: str | None = None
    size: int | None = None
    stream: str | None = None  # "hls" / "dash": url is the stream's manifest
    quality: str | None = None  # quality id chosen in the browser ("1080p", "audio")

    def to_message(self) -> dict:
        return {"type": "download", **{k: v for k, v in asdict(self).items() if v is not None}}


@dataclass(frozen=True)
class AnalyzeRequest:
    """Which qualities does this stream have? ``urls``: manifests the page loaded."""

    urls: tuple[str, ...]
    page_url: str | None = None
    cookies: str | None = None
    user_agent: str | None = None

    def to_message(self) -> dict:
        message = {"type": "analyze", "urls": list(self.urls)}
        message.update({k: v for k, v in (("page_url", self.page_url), ("cookies", self.cookies),
                                          ("user_agent", self.user_agent)) if v})
        return message


def _text(message: dict, key: str) -> str | None:
    value = message.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise ProtocolError(f"'{key}' must be text")
    value = value.strip()
    if len(value) > _LIMITS[key]:
        raise ProtocolError(f"'{key}' is too long")
    if any(ch in value for ch in "\r\n\x00"):
        raise ProtocolError(f"'{key}' contains line breaks")
    return value or None


def request_type(message: object) -> str:
    if not isinstance(message, dict):
        raise ProtocolError("The request must be a JSON object")
    kind = message.get("type")
    if kind not in REQUEST_TYPES:
        raise ProtocolError(f"Unknown request type: {kind!r}")
    return kind


def parse_download(message: dict) -> DownloadRequest:
    url = _text(message, "url")
    if not url:
        raise ProtocolError("The request has no URL")
    try:
        url = validate_url(url)
    except UrlValidationError as exc:
        raise ProtocolError(str(exc)) from exc
    page_url = _text(message, "page_url")
    if page_url and not is_valid_url(page_url):
        page_url = None  # e.g. a file:// or chrome:// page: just not used as Referer
    elif page_url:
        page_url = validate_url(page_url)
    source = message.get("source", "link")
    if source not in SOURCES:
        raise ProtocolError(f"Unknown source: {source!r}")
    size = message.get("size")
    if not (isinstance(size, int) and not isinstance(size, bool) and size > 0):
        size = None
    stream = _text(message, "stream")
    if stream is not None and stream not in STREAM_KINDS:
        raise ProtocolError(f"Unknown stream type: {stream!r}")
    quality = _text(message, "quality")
    if quality is not None and (stream is None or not _QUALITY.match(quality)):
        raise ProtocolError("Invalid quality")
    return DownloadRequest(
        url=url, source=source, page_url=page_url, file_name=_text(message, "file_name"),
        mime=_text(message, "mime"), cookies=_text(message, "cookies"),
        user_agent=_text(message, "user_agent"), size=size, stream=stream, quality=quality,
    )


def _page_url(message: dict) -> str | None:
    page_url = _text(message, "page_url")
    return validate_url(page_url) if page_url and is_valid_url(page_url) else None


def parse_analyze(message: dict) -> AnalyzeRequest:
    urls = message.get("urls")
    if not isinstance(urls, list) or not urls:
        raise ProtocolError("The request has no stream address")
    checked: list[str] = []
    for value in urls[:MAX_ANALYZE_URLS]:
        url = _text({"url": value}, "url")
        if not url:
            continue
        try:
            url = validate_url(url)
        except UrlValidationError as exc:
            raise ProtocolError(str(exc)) from exc
        if url not in checked:
            checked.append(url)
    if not checked:
        raise ProtocolError("The request has no stream address")
    return AnalyzeRequest(urls=tuple(checked), page_url=_page_url(message),
                          cookies=_text(message, "cookies"), user_agent=_text(message, "user_agent"))
