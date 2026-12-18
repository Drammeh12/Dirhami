"""Exact money: Decimal amounts, fils rounding, currencies and exchange rates.

Floats are never used for money. Every conversion records the rate and where it
came from, so a converted figure can always be explained.
"""
from __future__ import annotations

import functools
import re
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

FILS = Decimal("0.01")
ZERO = Decimal("0")

# The UAE dirham has been pegged to the US dollar at 3.6725 since 1997
# (Central Bank of the UAE). It is the only rate Dirhami knows without being told.
PEGGED = {"USD": Decimal("3.6725")}

CURRENCY_WORDS = {
    "AED": ("aed", "dhs", "dh", "dirham", "dirhams", "درهم", "د.إ", "dirhams émiratis"),
    "USD": ("usd", "us$", "$", "dollar", "dollars", "دولار"),
    "EUR": ("eur", "€", "euro", "euros", "يورو"),
    "GBP": ("gbp", "£", "pound", "sterling"),
    "SAR": ("sar", "riyal", "ريال"),
    "INR": ("inr", "₹", "rupee"),
}


def q(x: Decimal) -> Decimal:
    """Round to the nearest fils, half up (how UAE invoices round)."""
    return x.quantize(FILS, rounding=ROUND_HALF_UP)


_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩٫٬", "0123456789.,")


def parse_amount(raw) -> Decimal | None:
    """Read an amount as written in a statement: '1,234.50', '(500.00)', '-75', 'AED 12,000',
    '1 234,50' (French style) or Arabic-Indic digits. Returns None when there is no number."""
    if raw is None:
        return None
    if isinstance(raw, Decimal):
        return raw
    if isinstance(raw, (int,)):
        return Decimal(raw)
    if isinstance(raw, float):
        return q(Decimal(repr(raw)))
    s = str(raw).strip().translate(_ARABIC_DIGITS)
    if not s or s in {"-", "—", "–"}:
        return None
    neg = False
    if s.startswith("(") and s.endswith(")"):
        neg, s = True, s[1:-1]
    s = re.sub(r"[A-Za-z؀-ۿ$€£₹\s  ]", "", s)
    if s.endswith("-"):
        neg, s = True, s[:-1]
    if s.startswith("-"):
        neg, s = (not neg), s[1:]
    if s.startswith("+"):
        s = s[1:]
    if not s:
        return None
    # Decide which separator is the decimal point.
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        head, _, tail = s.rpartition(",")
        s = (head.replace(",", "") + "." + tail) if len(tail) in (1, 2) else s.replace(",", "")
    try:
        v = Decimal(s)
    except InvalidOperation:
        return None
    return -v if neg else v


def detect_currency(*texts: str, default: str = "AED") -> str:
    # The same descriptions come back thousands of times in one register: the answer is remembered per text.
    return _detect(" ".join(t for t in texts if t).lower()) or default


_CODE_RES = None


@functools.lru_cache(maxsize=20000)
def _detect(blob: str) -> str:
    global _CODE_RES
    if _CODE_RES is None:
        _CODE_RES = ([(code, re.compile(rf"\b{code.lower()}\b")) for code in CURRENCY_WORDS],
                     [(code, re.compile(rf"(?<![a-z]){re.escape(w)}(?![a-z])") if re.match(r"[a-z]", w) else w)
                      for code, words in CURRENCY_WORDS.items() for w in words if len(w) >= 3])
    codes, words = _CODE_RES
    for code, rx in codes:
        if rx.search(blob):
            return code
    # Words in Latin letters must stand alone ("aed" is not in "paediatric"); symbols and Arabic need not.
    for code, w in words:
        if (w.search(blob) if not isinstance(w, str) else w in blob):
            return code
    return ""


@dataclass
class Conversion:
    amount_aed: Decimal
    rate: Decimal
    source: str  # "same currency", "CBUAE peg", "rate table (date)", or "missing"

    def as_dict(self):
        return {"amount_aed": str(self.amount_aed), "rate": str(self.rate), "source": self.source}


class FxTable:
    """Exchange rates to AED, by currency and date. Rates come from a document the
    user provides (for example a Central Bank rate sheet); only the USD peg is built in."""

    def __init__(self):
        self.rates: dict[str, list[tuple[date, Decimal, str]]] = {}

    def add(self, currency: str, on: date, rate: Decimal, source: str):
        self.rates.setdefault(currency.upper(), []).append((on, rate, source))
        self.rates[currency.upper()].sort()

    def convert(self, amount: Decimal, currency: str, on: date | None) -> Conversion:
        cur = (currency or "AED").upper()
        if cur == "AED":
            return Conversion(q(amount), Decimal("1"), "same currency")
        table = self.rates.get(cur)
        if table:
            # The latest rate on or before the date; else the earliest one we have.
            best = None
            for d, r, src in table:
                if on is None or d <= on:
                    best = (d, r, src)
            if best is None:
                best = table[0]
            d, r, src = best
            return Conversion(q(amount * r), r, f"{src} ({d.isoformat()})")
        if cur in PEGGED:
            return Conversion(q(amount * PEGGED[cur]), PEGGED[cur], "CBUAE peg")
        return Conversion(q(amount), Decimal("0"), "missing")


def fmt(amount: Decimal | str | None, currency: str = "AED", lang: str = "en") -> str:
    """Human formatting: 'AED 50,000.00' / '50 000,00 AED' / '50,000.00 د.إ'."""
    if amount is None:
        return "—"
    a = q(Decimal(str(amount)))
    neg = a < 0
    whole, _, frac = f"{abs(a):.2f}".partition(".")
    groups = []
    while len(whole) > 3:
        groups.insert(0, whole[-3:])
        whole = whole[:-3]
    groups.insert(0, whole)
    if lang == "fr":
        s = " ".join(groups) + "," + frac
        return f"{'-' if neg else ''}{s} {currency}"
    s = ",".join(groups) + "." + frac
    if lang == "ar":
        cur = "د.إ" if currency == "AED" else currency
        return f"{'-' if neg else ''}{s} {cur}"
    return f"{'-' if neg else ''}{currency} {s}"
