"""One set of translations for the website, the app, reports and letters.
The JSON files in web/i18n are shared by the browser and the server."""
from __future__ import annotations

import json
import os
import re

LANGS = ("en", "ar")  # French is kept in the code base but not offered
_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web", "i18n")
_cache: dict = {}


def bundle(lang: str) -> dict:
    lang = lang if lang in LANGS else "en"
    if lang not in _cache:
        with open(os.path.join(_DIR, f"{lang}.json"), encoding="utf-8") as f:
            _cache[lang] = json.load(f)
    return _cache[lang]


def t(lang: str, key: str, **params) -> str:
    s = bundle(lang).get(key)
    if s is None:
        s = bundle("en").get(key, key)
    def put(m):
        v = params.get(m.group(1))
        if v is None:
            return m.group(0)
        # In Arabic, isolate inserted values so English names, references and amounts keep their own direction.
        return f"\u2068{v}\u2069" if lang == "ar" and re.search(r"[A-Za-z]", str(v)) else str(v)
    return re.sub(r"\{(\w+)\}", put, s)


def has(lang: str, key: str) -> bool:
    return key in bundle(lang) or key in bundle("en")


# Arabic shows numbers in Arabic-Indic digits (٠١٢٣٤٥٦٧٨٩), with Arabic separators.
# Codes that contain Latin letters (INV-2026-0142, TT-77102, emails, web addresses) stay as written.
_AR_DIGITS = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")
_TOKEN = re.compile(r"\S+")


def arabic_digits(text: str) -> str:
    def conv(m):
        tok = m.group(0)
        if re.search(r"[A-Za-z@/_]", tok):
            return tok
        tok = re.sub(r"(\d),(?=\d)", "\\1٬", tok)
        tok = re.sub(r"(\d)\.(?=\d)", "\\1٫", tok)
        tok = re.sub(r"(\d)%", "\\1٪", tok)
        return tok.translate(_AR_DIGITS)
    return _TOKEN.sub(conv, text) if isinstance(text, str) else text


def html_arabic_digits(html: str) -> str:
    """Convert the visible text of an HTML document, never its tags, styles or scripts."""
    parts = re.split(r"(<style.*?</style>|<script.*?</script>|<[^>]+>)", html, flags=re.S | re.I)
    return "".join(p if p.startswith("<") else arabic_digits(p) for p in parts)
