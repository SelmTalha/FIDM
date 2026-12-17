"""Validation and normalisation of download URLs.

Only http and https are accepted. URLs with embedded credentials
(``https://user:pass@host``) are rejected so that passwords never end up in
the database or the logs.
"""

from __future__ import annotations

from urllib.parse import urlsplit, urlunsplit

ALLOWED_SCHEMES = frozenset({"http", "https"})
MAX_URL_LENGTH = 8192


class UrlValidationError(ValueError):
    """The URL cannot be downloaded by FIDM; the message is user-readable."""


def validate_url(raw: str) -> str:
    """Return a normalised URL or raise ``UrlValidationError``.

    Normalisation lower-cases the scheme and host and drops the fragment
    (which is never sent to the server). Path and query are kept verbatim.
    """
    if not isinstance(raw, str):
        raise UrlValidationError("The URL must be text.")
    url = raw.strip()
    if not url:
        raise UrlValidationError("Enter a URL.")
    if len(url) > MAX_URL_LENGTH:
        raise UrlValidationError(f"The URL is longer than {MAX_URL_LENGTH} characters.")
    if any(ch.isspace() or ord(ch) < 0x20 or ord(ch) == 0x7F for ch in url):
        raise UrlValidationError("The URL contains spaces or control characters.")

    parts = urlsplit(url)
    scheme = parts.scheme.lower()
    if not scheme:
        raise UrlValidationError("The URL must start with http:// or https://.")
    if scheme not in ALLOWED_SCHEMES:
        raise UrlValidationError(f"'{scheme}:' links are not supported; use http or https.")
    if parts.username is not None or parts.password is not None:
        raise UrlValidationError("URLs with an embedded user name or password are not accepted.")

    host = parts.hostname
    if not host:
        raise UrlValidationError("The URL has no host name.")
    try:
        port = parts.port
    except ValueError:
        raise UrlValidationError("The URL has an invalid port number.") from None
    try:
        host.encode("idna")
    except UnicodeError:
        raise UrlValidationError("The host name is not valid.") from None

    if ":" in host:  # IPv6 literal
        netloc = f"[{host}]"
    else:
        netloc = host
    if port is not None:
        netloc = f"{netloc}:{port}"
    return urlunsplit((scheme, netloc, parts.path or "/", parts.query, ""))


def is_valid_url(raw: str) -> bool:
    try:
        validate_url(raw)
    except UrlValidationError:
        return False
    return True
