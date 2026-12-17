"""Interface language.

English is the source language and the default. ``tr("English text")``
returns the text in the chosen language (falling back to English), and
``tr_message`` also translates the error messages that come from the core.
The language is chosen in Options and stored in config.json; it is applied
when FIDM starts.
"""

from __future__ import annotations

import re

from desktop.i18n_tr import MESSAGE_PATTERNS_TR, TR

LANGUAGES = {"en": "English", "tr": "Türkçe"}
_CATALOGS = {"tr": TR}
_PATTERNS = {"tr": MESSAGE_PATTERNS_TR}

_language = "en"


def set_language(code: str) -> None:
    global _language
    _language = code if code in LANGUAGES else "en"


def language() -> str:
    return _language


def tr(text: str, **values) -> str:
    """Translate ``text`` (an English source string) and fill in {placeholders}."""
    translated = _CATALOGS.get(_language, {}).get(text, text)
    return translated.format(**values) if values else translated


_MONTHS_TR = ("Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos",
              "Eylül", "Ekim", "Kasım", "Aralık")
_DAYS_TR = ("Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar")


def short_date(day) -> str:
    """'05 Dec' / '05 Ara'."""
    if _language == "tr":
        return f"{day:%d} {_MONTHS_TR[day.month - 1][:3]}"
    return day.strftime("%d %b")


def long_date(day) -> str:
    """'Friday 05 December' / '05 Aralık Cuma'."""
    if _language == "tr":
        return f"{day:%d} {_MONTHS_TR[day.month - 1]} {_DAYS_TR[day.weekday()]}"
    return day.strftime("%A %d %B")


def tr_message(text: str | None) -> str:
    """Translate a message from the core (errors, validation), if known."""
    if not text:
        return text or ""
    catalog = _CATALOGS.get(_language)
    if catalog is None:
        return text
    if text in catalog:
        return catalog[text]
    for pattern, template in _PATTERNS.get(_language, ()):
        match = re.fullmatch(pattern, text, re.DOTALL)
        if match:
            groups = {k: tr_message(v) if k == "inner" else v for k, v in match.groupdict().items()}
            return template.format(**groups)
    return text
