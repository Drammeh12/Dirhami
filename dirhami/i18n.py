"""One set of translations for the website, the app, reports and letters.
The JSON files in web/i18n are shared by the browser and the server."""
from __future__ import annotations

import json
import os
import re

LANGS = ("en", "ar", "fr")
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
    return re.sub(r"\{(\w+)\}", lambda m: str(params.get(m.group(1), m.group(0))), s)


def has(lang: str, key: str) -> bool:
    return key in bundle(lang) or key in bundle("en")
