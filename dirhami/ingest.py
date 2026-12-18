"""Document intelligence: read CSV, Excel and PDF files, work out what each one is,
and turn it into normalised records that keep a pointer to where they came from.

Nothing here guesses a number. If a value cannot be read it is left empty and the
record is flagged, so the gap is visible instead of being filled in.
"""
from __future__ import annotations

import csv
import io
import re
import unicodedata
from datetime import date, datetime, timedelta
from decimal import Decimal

from .money import ZERO, detect_currency, parse_amount, q

# ---------------------------------------------------------------- headers
# Canonical field -> words that announce it in English, Arabic and French.
SYN = {
    "date": ["date", "txn date", "transaction date", "payment date", "date paid", "paid date", "payment run date", "value date", "posting date", "invoice date", "doc date",
             "التاريخ", "تاريخ", "تاريخ المعاملة", "تاريخ الفاتورة", "date d'opération", "date de valeur", "date facture"],
    "description": ["description", "narrative", "details", "particulars", "memo", "narration", "transaction details",
                    "البيان", "الوصف", "التفاصيل", "libellé", "libelle", "désignation"],
    "reference": ["reference", "ref", "ref no", "reference no", "cheque no", "voucher", "voucher no", "document no", "doc no",
                  "transaction id", "payment ref", "transaction number", "transaction no", "transaction ref", "payment number", "payment id", "payment reference", "المرجع", "رقم المرجع", "référence", "reference paiement"],
    "debit": ["debit", "debits", "withdrawal", "withdrawals", "money out", "paid out", "dr", "مدين", "سحب", "سحوبات", "débit"],
    "credit": ["credit", "credits", "deposit", "deposits", "money in", "paid in", "cr", "دائن", "إيداع", "ايداع", "إيداعات", "crédit"],
    "balance": ["balance", "running balance", "closing balance", "الرصيد", "solde"],
    "amount": ["amount", "value", "transaction amount", "amount paid", "amount £", "amount gbp", "value £", "total value", "line amount", "المبلغ", "القيمة", "montant"],
    "account": ["account", "gl account", "ledger account", "account name", "account code", "الحساب", "اسم الحساب", "compte"],
    "invoice_no": ["invoice no", "invoice number", "invoice #", "inv no", "invoice", "bill no", "رقم الفاتورة",
                   "n° facture", "numéro de facture", "no facture", "facture"],
    "customer": ["customer", "client", "customer name", "buyer", "العميل", "اسم العميل", "client"],
    "supplier": ["supplier", "vendor", "supplier name", "seller", "payee", "vendor name", "payee name", "creditor", "creditor name", "beneficiary", "beneficiary name", "merchant", "merchant name", "المورد", "اسم المورد", "fournisseur"],
    "counterparty": ["counterparty", "party", "name", "الطرف", "tiers"],
    "trn": ["trn", "tax registration number", "supplier trn", "customer trn", "vat number", "رقم التسجيل الضريبي",
            "numéro d'enregistrement fiscal", "trn fournisseur"],
    "net": ["net", "net amount", "taxable amount", "amount excl vat", "amount excluding vat", "excl vat", "subtotal",
            "المبلغ الخاضع للضريبة", "المبلغ قبل الضريبة", "montant ht", "ht"],
    "vat": ["vat", "vat amount", "tax amount", "output vat", "input vat", "ضريبة القيمة المضافة", "مبلغ الضريبة", "tva", "montant tva"],
    "gross": ["total", "gross", "gross amount", "amount incl vat", "total amount", "invoice total", "الإجمالي",
              "المبلغ الإجمالي", "ttc", "total ttc", "montant ttc"],
    "vat_rate": ["vat rate", "vat %", "tax rate", "rate %", "نسبة الضريبة", "taux tva", "taux de tva"],
    "currency": ["currency", "ccy", "cur", "العملة", "devise"],
    "emirate": ["emirate", "place of supply", "الإمارة", "مكان التوريد", "émirat"],
    "category": ["category", "account description", "subjective description", "expense description", "expense type", "expense category", "nature", "expense area", "expenditure category", "service area", "department", "directorate", "cost centre", "cost center", "service expense", "purpose", "الفئة", "نوع المصروف", "catégorie"],
    "treatment": ["vat treatment", "tax code", "vat code", "المعاملة الضريبية", "traitement tva", "code tva"],
    "fees": ["fee", "fees", "commission", "processing fee", "الرسوم", "العمولة", "frais", "commission"],
    "payout": ["payout", "payout id", "settlement", "settlement id", "batch", "batch id", "رقم التسوية", "versement"],
    "rate": ["exchange rate", "rate to aed", "fx rate", "aed rate", "سعر الصرف", "taux de change"],
    "type": ["type", "transaction type", "نوع", "type d'opération"],
    "due_date": ["due date", "تاريخ الاستحقاق", "échéance", "date d'échéance"],
}


def _norm(s) -> str:
    s = unicodedata.normalize("NFKC", str(s or "")).strip().lower()
    s = re.sub(r"[\s_\-:/.]+", " ", s)
    return s.strip(" #()")


_SYN_NORM = {k: sorted({_norm(w) for w in v}, key=len, reverse=True) for k, v in SYN.items()}


_QUALIFIERS = ("type", "code", "line", "level", "creation", "date")


def map_header(cell) -> str | None:
    h = _norm(cell)
    if not h:
        return None
    for field, words in _SYN_NORM.items():
        if h in words:
            return field
    # Longer, more specific phrases first ("vat amount" before "amount").
    # A trailing word that changes the meaning ("Vendor Type", "Cost Centre Code", "Invoice Line Number",
    # "Invoice Creation Date", "Cost Centre Level 2 Description") blocks a match on the rest of the heading.
    quals = [q for q in _QUALIFIERS if re.search(rf"\b{q}\b", h)]
    best, best_len = None, 0
    for field, words in _SYN_NORM.items():
        for w in words:
            if any(q not in w for q in quals):
                continue
            if len(w) > 2 and (h.startswith(w + " ") or h.endswith(" " + w) or f" {w} " in f" {h} ") and len(w) > best_len:
                best, best_len = field, len(w)
    return best


# ---------------------------------------------------------------- dates
MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6, "jul": 7, "aug": 8, "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12,
    "janv": 1, "févr": 2, "fevr": 2, "mars": 3, "avr": 4, "mai": 5, "juin": 6, "juil": 7, "août": 8, "aout": 8, "déc": 12,
    "janvier": 1, "février": 2, "fevrier": 2, "avril": 4, "juillet": 7, "septembre": 9, "octobre": 10, "novembre": 11, "décembre": 12,
    "يناير": 1, "فبراير": 2, "مارس": 3, "أبريل": 4, "ابريل": 4, "مايو": 5, "يونيو": 6, "يوليو": 7, "أغسطس": 8, "اغسطس": 8,
    "سبتمبر": 9, "أكتوبر": 10, "اكتوبر": 10, "نوفمبر": 11, "ديسمبر": 12,
}
_AR_DIG = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")


def parse_date(raw) -> date | None:
    """UAE documents write day first (05/10/2026 is 5 October). ISO dates are also read."""
    if raw is None or raw == "":
        return None
    if isinstance(raw, datetime):
        return raw.date()
    if isinstance(raw, date):
        return raw
    if isinstance(raw, (int, float)) and 20000 < float(raw) < 80000:  # an Excel serial date
        return date(1899, 12, 30) + timedelta(days=int(raw))
    s = str(raw).strip().translate(_AR_DIG)
    m = re.match(r"^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", s)
    if m:
        y, mo, d = map(int, m.groups())
        return _safe(y, mo, d)
    m = re.match(r"^(\d{1,2})[-/.](\d{1,2})[-/.](\d{2,4})", s)
    if m:
        d, mo, y = map(int, m.groups())
        y += 2000 if y < 100 else 0
        if mo > 12 and d <= 12:  # clearly month-first
            d, mo = mo, d
        return _safe(y, mo, d)
    m = re.match(r"^(\d{1,2})[\s\-]+([^\s\-\d,]+)[\s\-,]+(\d{2,4})", s)
    if m:
        d, mon, y = m.groups()
        mo = MONTHS.get(_norm(mon).rstrip("."), MONTHS.get(_norm(mon)[:3]))
        if mo:
            y = int(y) + (2000 if int(y) < 100 else 0)
            return _safe(y, mo, int(d))
    m = re.match(r"^([A-Za-z]+)\.?\s+(\d{1,2}),?\s+(\d{4})", s)
    if m:
        mon, d, y = m.groups()
        mo = MONTHS.get(mon.lower()[:3])
        if mo:
            return _safe(int(y), mo, int(d))
    return None


def _safe(y, mo, d):
    try:
        return date(y, mo, d)
    except ValueError:
        return None


# ---------------------------------------------------------------- reading files
class Table:
    def __init__(self, name: str, header_row: int, headers: list, rows: list[tuple[int, list]], page: int | None = None):
        self.name, self.header_row, self.headers, self.rows, self.page = name, header_row, headers, rows, page
        self.fields = [map_header(h) for h in headers]


def _find_header(rows: list[list]) -> int | None:
    """The row that names the most columns. Reports often start with a few lines of settings
    ("From Payment Date", "Threshold Amount") that look like headers but are not."""
    best, best_hits = None, 1
    for i, row in enumerate(rows[:20]):
        hits = {map_header(c) for c in row if c not in (None, "")} - {None}
        if len(hits) > best_hits:
            best, best_hits = i, len(hits)
    return best


def _table_from_rows(name, rows, page=None, offset=0) -> Table | None:
    rows = [[("" if c is None else c) for c in r] for r in rows]
    hi = _find_header(rows)
    if hi is None:
        return None
    body = []
    for j, r in enumerate(rows[hi + 1:], start=hi + 2 + offset):
        if any(str(c).strip() for c in r):
            body.append((j, r))
    t = Table(name, hi + 1 + offset, rows[hi], body, page)
    t.preamble = rows[:hi]
    return t


def _redactions(t: Table) -> int:
    return sum(1 for _, row in t.rows for c in row if isinstance(c, str) and c.strip().lower() == "redacted")


def _prefer_redacted(tables: list[Table]) -> list[Table]:
    """Workbooks are often published with a working sheet and a redacted copy of it (same columns,
    same number of rows, private names replaced by "Redacted"). Keep only the redacted copy, so
    names that the publisher withheld are never read, stored or shown."""
    keep = []
    for t in tables:
        twins = [o for o in tables if o is not t and [str(h) for h in o.headers] == [str(h) for h in t.headers]
                 and len(o.rows) == len(t.rows)]
        if twins and any(_redactions(o) > _redactions(t) for o in twins):
            continue
        keep.append(t)
    return keep


def _csv_dialect(text: str):
    """The delimiter of a CSV file. Exports often start with title lines (a report name, a date
    range) that confuse the sniffer, so it looks at the widest lines, and falls back to commas."""
    if not text.strip():
        return csv.excel
    lines = text.splitlines()[:200]
    sample = "\n".join(sorted(lines, key=lambda ln: -max(ln.count(d) for d in ",;\t|"))[:40])
    for chunk in (text[:4096], sample):
        try:
            return csv.Sniffer().sniff(chunk, delimiters=",;\t|")
        except csv.Error:
            continue
    return csv.excel


def read_tables(filename: str, data: bytes) -> tuple[list[Table], str]:
    """Return (tables, free_text). Free text is kept for single documents such as one tax invoice."""
    ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    if ext in ("csv", "txt", "tsv"):
        text = data.decode("utf-8-sig", errors="replace")
        dialect = _csv_dialect(text)
        rows = list(csv.reader(io.StringIO(text), dialect))
        t = _table_from_rows(filename, rows)
        return ([t] if t else []), text
    if ext in ("xlsx", "xlsm"):
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True, read_only=True)
        tables = []
        for ws in wb.worksheets:
            rows = [list(r) for r in ws.iter_rows(values_only=True)]
            t = _table_from_rows(ws.title, rows)
            if t and t.rows:
                tables.append(t)
        # Lookup sheets (a list of supplier names, say) carry no money and are not records.
        money = {"amount", "debit", "credit", "net", "gross", "vat"}
        return [t for t in _prefer_redacted(tables) if money & set(t.fields)], ""
    if ext == "pdf":
        import pdfplumber
        tables, texts = [], []
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            for pno, page in enumerate(pdf.pages, start=1):
                texts.append(page.extract_text() or "")
                for raw in page.extract_tables() or []:
                    t = _table_from_rows(f"page {pno}", raw, page=pno)
                    if t and t.rows:
                        tables.append(t)
        text = "\n".join(texts)
        if not tables:
            t = _statement_from_text(text)
            if t:
                tables.append(t)
        return tables, text
    raise ValueError(f"unsupported file type: .{ext}")


_LINE = re.compile(r"^(\d{1,2}[/\-.]\d{1,2}[/\-.]\d{2,4}|\d{4}-\d{2}-\d{2})\s+(.*?)\s+(-?[\d,]+\.\d{2})\s+(-?[\d,]+\.\d{2})$")


def _statement_from_text(text: str) -> Table | None:
    """Fallback for statements printed without ruled tables: 'date  details  amount  balance'."""
    rows = []
    for i, line in enumerate(text.splitlines(), start=1):
        m = _LINE.match(line.strip())
        if m:
            rows.append((i, [m.group(1), m.group(2), m.group(3), m.group(4)]))
    if len(rows) < 3:
        return None
    return Table("text", 0, ["date", "description", "amount", "balance"], rows)


# ---------------------------------------------------------------- classification
KINDS = ("bank", "ledger", "sales_invoices", "purchase_invoices", "provider", "fx", "tax_invoice", "payments")


def classify(table: Table, filename: str) -> tuple[str, float, list[str]]:
    f = set(x for x in table.fields if x)
    name = _norm(filename + " " + table.name)
    why = []
    scores = {k: 0.0 for k in KINDS}
    if "balance" in f:
        scores["bank"] += 3; why.append("balance column")
    if {"debit", "credit"} <= f:
        scores["bank"] += 1; scores["ledger"] += 1
    if "account" in f:
        scores["ledger"] += 3; why.append("account column")
    if "invoice_no" in f and ({"net", "vat", "gross"} & f):
        scores["sales_invoices"] += 2; scores["purchase_invoices"] += 2; why.append("invoice number with amounts")
    if "customer" in f:
        scores["sales_invoices"] += 2; why.append("customer column")
    if "supplier" in f:
        scores["purchase_invoices"] += 2; why.append("supplier column")
    # A payments register: who was paid, how much and when, with no VAT split (supplier payments, "spend over £500").
    if "supplier" in f and ({"amount", "net", "gross"} & f) and "vat" not in f and "balance" not in f:
        scores["payments"] += 3; why.append("supplier payments without a VAT split")
        if not ({"debit", "credit"} & f):
            # A ledger records debits and credits; a register of supplier payments has one amount per payment,
            # even when it names the budget account each payment was charged to.
            scores["payments"] += 2; why.append("one amount per payment, not debits and credits")
    if "fees" in f and ({"payout", "gross", "net", "amount"} & f):
        scores["provider"] += 3; why.append("fees with settlement amounts")
    if "payout" in f:
        scores["provider"] += 2
    if "rate" in f and "currency" in f and not ({"debit", "credit", "gross", "net"} & f):
        scores["fx"] += 5; why.append("currency with exchange rate")
    for word, kind, pts in [("statement", "bank", 2), ("bank", "bank", 2), ("كشف", "bank", 2), ("relevé", "bank", 2),
                            ("ledger", "ledger", 3), ("general ledger", "ledger", 2), ("gl", "ledger", 1), ("cash book", "ledger", 2),
                            ("دفتر", "ledger", 3), ("grand livre", "ledger", 3),
                            ("sales", "sales_invoices", 2), ("receivable", "sales_invoices", 1), ("مبيعات", "sales_invoices", 2), ("ventes", "sales_invoices", 2),
                            ("purchase", "purchase_invoices", 2), ("bills", "purchase_invoices", 2), ("payable", "purchase_invoices", 1),
                            ("مشتريات", "purchase_invoices", 2), ("achats", "purchase_invoices", 2),
                            ("payout", "provider", 2), ("settlement", "provider", 2), ("stripe", "provider", 2), ("paystack", "provider", 2),
                            ("flutterwave", "provider", 2), ("network international", "provider", 2), ("acquirer", "provider", 2),
                            ("fx", "fx", 1), ("exchange", "fx", 2), ("rates", "fx", 1),
                            ("payments", "payments", 2), ("spend", "payments", 2), ("spending", "payments", 2), ("expenditure", "payments", 2),
                            ("over 500", "payments", 2), ("transparency", "payments", 1), ("supplier payments", "payments", 2)]:
        if re.search(rf"(^|\s){re.escape(word)}(\s|$)", name) or (not word.isascii() and word in name):
            scores[kind] += pts
    kind = max(scores, key=lambda k: scores[k])
    total = sum(scores.values()) or 1
    conf = round(scores[kind] / total, 2) if scores[kind] else 0.0
    if scores[kind] == 0:
        return "unknown", 0.0, ["no recognisable columns"]
    return kind, conf, why


# ---------------------------------------------------------------- normalising
_TRN = re.compile(r"\b(1\d{14})\b")


def _cell(table: Table, row: list, field: str):
    for i, fld in enumerate(table.fields):
        if fld == field and i < len(row) and str(row[i]).strip() != "":
            return row[i]
    return None


def _clean(v) -> str:
    return " ".join(str(v or "").split())  # runs of spaces, tabs and line breaks become one space


_UK_BODY = re.compile(r"\b(london borough|borough council|county council|city council|district council|nhs|£|gbp)\b", re.I)


def _preamble_currency(table: Table) -> str | None:
    """The lines above the column headings of a report often say whose report it is
    ("Business Unit: London Borough of Croydon"). Used only when the columns name no currency."""
    text = " ".join(str(c) for row in getattr(table, "preamble", []) for c in row if c not in (None, ""))
    if not text:
        return None
    cur = detect_currency(text, default="")
    if cur:
        return cur
    return "GBP" if _UK_BODY.search(text) or "£" in text else None


def normalise(table: Table, kind: str, doc_id: str, default_currency="AED", org_trn: str | None = None) -> list[dict]:
    out = []
    # A currency named in the column headings ("Amount (£)", "Value GBP") applies to the whole table.
    heads = " ".join(str(h) for h in table.headers)
    sym = next((c for c, s in (("GBP", "£"), ("EUR", "€"), ("INR", "₹"), ("USD", "$")) if s in heads), None)
    default_currency = sym or detect_currency(heads, default=_preamble_currency(table) or default_currency)
    for rowno, row in table.rows:
        g = lambda f: _cell(table, row, f)  # noqa: E731
        flags = []
        d = parse_date(g("date"))
        if g("date") is not None and d is None:
            flags.append("unreadable_date")
        elif d is None:
            flags.append("missing_date")
        desc = _clean(g("description"))
        ref = _clean(g("reference"))
        cur = (_clean(g("currency")).upper() or detect_currency(desc, default=default_currency))[:3]
        where = {"sheet": table.name, "row": rowno} if table.page is None else {"page": table.page, "row": rowno}
        rec = {"doc_id": doc_id, "kind": kind, "where": where, "date": d.isoformat() if d else None, "description": desc,
               "reference": ref, "currency": cur, "flags": flags, "raw": {str(h): _clean(c) for h, c in zip(table.headers, row) if str(h).strip()}}
        if kind in ("bank", "ledger"):
            debit, credit, amount = parse_amount(g("debit")), parse_amount(g("credit")), parse_amount(g("amount"))
            if kind == "bank":
                signed = (credit or ZERO) - (debit or ZERO) if (debit is not None or credit is not None) else amount
            else:
                # In the bank account of a ledger, a debit is money coming in.
                signed = (debit or ZERO) - (credit or ZERO) if (debit is not None or credit is not None) else amount
            if signed is None:
                rec["flags"].append("missing_amount")
                continue_flag = True
            else:
                continue_flag = False
            rec["amount"] = str(q(signed)) if signed is not None else None
            if kind == "bank":
                bal = parse_amount(g("balance"))
                rec["balance"] = str(q(bal)) if bal is not None else None
            else:
                rec["account"] = _clean(g("account"))
            rec["counterparty"] = _clean(g("counterparty") or g("customer") or g("supplier"))
            if continue_flag and not desc:
                continue  # a blank spacer line
        elif kind in ("sales_invoices", "purchase_invoices"):
            net, vat, gross = parse_amount(g("net")), parse_amount(g("vat")), parse_amount(g("gross"))
            if gross is None and net is not None and vat is not None:
                gross = net + vat
            if net is None and gross is not None and vat is not None:
                net = gross - vat
            rate_raw = _clean(g("vat_rate")).replace("%", "")
            rec.update({
                "invoice_no": _clean(g("invoice_no")) or ref,
                "counterparty": _clean(g("customer") if kind == "sales_invoices" else g("supplier")) or _clean(g("counterparty")),
                "trn": _only_trn(g("trn")), "trn_raw": _clean(g("trn")),
                "net": _s(net), "vat": _s(vat), "gross": _s(gross),
                "vat_rate": rate_raw or None, "emirate": _clean(g("emirate")), "category": _clean(g("category")),
                "treatment": _clean(g("treatment")), "due_date": (parse_date(g("due_date")) or None) and parse_date(g("due_date")).isoformat(),
            })
            if gross is None:
                rec["flags"].append("missing_amount")
            if not rec["invoice_no"]:
                rec["flags"].append("missing_invoice_no")
            if not rec["reference"]:
                rec["reference"] = rec["invoice_no"]
        elif kind == "payments":
            amount = parse_amount(g("amount"))
            if amount is None:
                amount = parse_amount(g("net")) if g("net") is not None else parse_amount(g("gross"))
            rec.update({"amount": _s(amount), "counterparty": _clean(g("supplier")) or _clean(g("counterparty")),
                        "invoice_no": _clean(g("invoice_no")), "category": _clean(g("category"))})
            if not rec["description"]:
                rec["description"] = rec["category"] or rec["counterparty"]
            if amount is None:
                rec["flags"].append("missing_amount")
        elif kind == "provider":
            gross, fees, net = parse_amount(g("gross") or g("amount")), parse_amount(g("fees")), parse_amount(g("net"))
            if net is None and gross is not None:
                net = gross - abs(fees or ZERO)
            rec.update({"gross": _s(gross), "fees": _s(abs(fees) if fees is not None else None), "net": _s(net),
                        "payout": _clean(g("payout")) or ref, "type": _clean(g("type")).lower(),
                        "counterparty": _clean(g("counterparty") or g("customer"))})
            if not rec["reference"]:
                rec["reference"] = rec["payout"]
        elif kind == "fx":
            rec.update({"rate": _s(parse_amount(g("rate")), places=6), "currency": _clean(g("currency")).upper()[:3]})
        out.append(rec)
    return out


def _s(v, places=2):
    if v is None:
        return None
    return str(q(v)) if places == 2 else str(Decimal(v).quantize(Decimal(10) ** -places))


def _only_trn(v) -> str | None:
    m = _TRN.search(re.sub(r"[\s\-]", "", str(v or "")))
    return m.group(1) if m else None


# ---------------------------------------------------------------- single tax invoices
def parse_single_invoice(text: str, doc_id: str, filename: str, org_trn: str | None, org_name: str | None) -> dict | None:
    """Read one invoice laid out as a document (not a table): its number, date, parties,
    TRNs and totals. Each field is only taken if it is clearly printed."""
    t = text.translate(_AR_DIG)
    low = t.lower()
    titled = bool(re.search(r"tax\s+invoice|فاتورة\s+ضريبية|facture\s+(fiscale|avec\s+tva)", low))
    is_credit = bool(re.search(r"tax\s+credit\s+note|إشعار\s+دائن\s+ضريبي|avoir", low))
    if not titled and not is_credit and not re.search(r"\binvoice\b|فاتورة|facture", low):
        return None

    def grab(*patterns):
        for p in patterns:
            m = re.search(p, t, re.I | re.M)
            if m:
                return m.group(1).strip()
        return None

    inv_no = grab(r"(?:invoice|credit note)\s*(?:no\.?|number|#)\s*[:\-]?\s*([A-Z0-9][A-Z0-9\-/]+)",
                  r"رقم\s+(?:الفاتورة|الإشعار)\s*[:\-]?\s*([A-Z0-9][A-Z0-9\-/]+)", r"n[°o]\s*facture\s*[:\-]?\s*([A-Z0-9][A-Z0-9\-/]+)")
    d = parse_date(grab(r"(?:invoice\s+)?date(?:\s+of\s+issue)?\s*[:\-]\s*([^\n]+?)(?:\s{2,}|$)", r"التاريخ\s*[:\-]\s*([^\n]+)", r"date\s*[:\-]\s*([^\n]+)"))
    supply_d = parse_date(grab(r"date\s+of\s+supply\s*[:\-]\s*([^\n]+?)(?:\s{2,}|$)", r"تاريخ\s+التوريد\s*[:\-]\s*([^\n]+)"))
    trns = _TRN.findall(re.sub(r"(?<=\d)[\s\-](?=\d)", "", t))
    supplier_trn = grab(r"(?:supplier\s+)?trn\s*[:\-]?\s*(1\d{14})", r"رقم\s+التسجيل\s+الضريبي\s*[:\-]?\s*(1\d{14})")
    customer_trn = grab(r"(?:customer|buyer|recipient)\s+trn\s*[:\-]?\s*(1\d{14})")
    if supplier_trn and customer_trn == supplier_trn:
        customer_trn = None
    if not supplier_trn and trns:
        supplier_trn = trns[0]
    supplier = grab(r"^(?:from|supplier|seller)\s*[:\-]\s*(.+)$", r"^المورد\s*[:\-]\s*(.+)$", r"^fournisseur\s*[:\-]\s*(.+)$")
    customer = grab(r"^(?:bill\s+to|to|customer|buyer)\s*[:\-]\s*(.+)$", r"^العميل\s*[:\-]\s*(.+)$", r"^client\s*[:\-]\s*(.+)$")
    net = parse_amount(grab(r"(?:subtotal|total\s+excl(?:uding)?\.?\s+vat|taxable\s+amount|net\s+amount)\s*(?:\(?[A-Z]{3}\)?)?\s*[:\-]?\s*([\-\d,\.]+)",
                            r"المبلغ\s+الخاضع\s+للضريبة\s*[:\-]?\s*([\-\d,\.]+)"))
    vat = parse_amount(grab(r"^(?:vat|tax)\s*(?:amount)?\s*@?\s*(?:\d+(?:\.\d+)?\s*%)?\s*(?:\(?[A-Z]{3}\)?)?\s*[:\-]?\s*([\-\d,\.]+)\s*$",
                            r"ضريبة\s+القيمة\s+المضافة\s*[:\-]?\s*([\-\d,\.]+)"))
    gross = parse_amount(grab(r"(?:total\s+(?:amount\s+)?(?:due|payable|incl(?:uding)?\.?\s+vat)|invoice\s+total|grand\s+total)\s*(?:\(?[A-Z]{3}\)?)?\s*[:\-]?\s*([\-\d,\.]+)",
                              r"الإجمالي\s*[:\-]?\s*([\-\d,\.]+)"))
    vat_aed = parse_amount(grab(r"vat\s+(?:amount\s+)?in\s+aed\s*[:\-]?\s*([\-\d,\.]+)"))
    fx_rate = parse_amount(grab(r"exchange\s+rate\s*(?:used)?\s*[:\-]?\s*([\d\.]+)"))
    rate = grab(r"(\d{1,2}(?:\.\d+)?)\s*%")
    reverse_charge = bool(re.search(r"reverse\s+charge|الاحتساب\s+العكسي|autoliquidation", low))
    emirate = None
    for em in ("Abu Dhabi", "Dubai", "Sharjah", "Ajman", "Umm Al Quwain", "Ras Al Khaimah", "Fujairah"):
        if re.search(rf"place\s+of\s+supply\s*[:\-]?\s*{em}", t, re.I):
            emirate = em
    currency = detect_currency(grab(r"currency\s*[:\-]\s*([A-Za-z]{3})") or "", t[:2000])
    if gross is None and net is not None and vat is not None:
        gross = net + vat
    ours = (org_trn and supplier_trn == org_trn) or (org_name and supplier and org_name.lower() in supplier.lower())
    kind = "sales_invoices" if ours else "purchase_invoices"
    flags = []
    if not titled and not is_credit:
        flags.append("not_titled_tax_invoice")
    if not inv_no:
        flags.append("missing_invoice_no")
    if gross is None:
        flags.append("missing_amount")
    return {"doc_id": doc_id, "kind": kind, "where": {"page": 1}, "date": d.isoformat() if d else None,
            "supply_date": supply_d.isoformat() if supply_d else None, "description": (supplier if kind == "purchase_invoices" else customer) or filename,
            "reference": inv_no or "", "invoice_no": inv_no or "", "counterparty": (supplier if kind == "purchase_invoices" else customer) or "",
            "trn": (supplier_trn if kind == "purchase_invoices" else customer_trn), "supplier_trn": supplier_trn, "customer_trn": customer_trn,
            "net": _s(net), "vat": _s(vat), "gross": _s(gross), "vat_rate": rate, "currency": currency, "emirate": emirate or "",
            "category": "", "treatment": "reverse charge" if reverse_charge else "", "titled": titled, "credit_note": is_credit,
            "vat_aed": _s(vat_aed), "fx_rate": _s(fx_rate, 6) if fx_rate else None, "flags": flags, "single": True,
            "raw": {"text": t[:4000]}}


# ---------------------------------------------------------------- one entry point
MAX_BYTES = 15 * 1024 * 1024
ALLOWED = {"csv", "txt", "tsv", "xlsx", "xlsm", "pdf"}
MAGIC = {"pdf": b"%PDF", "xlsx": b"PK\x03\x04", "xlsm": b"PK\x03\x04"}


def validate(filename: str, data: bytes) -> str | None:
    """Reject anything that is not what it claims to be. Returns an error code or None."""
    ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    if ext not in ALLOWED:
        return "file_type"
    if len(data) > MAX_BYTES:
        return "file_size"
    if not data:
        return "file_empty"
    if ext in MAGIC and not data.startswith(MAGIC[ext]):
        return "file_content"
    if ext in ("csv", "txt", "tsv") and b"\x00" in data[:4096]:
        return "file_content"
    return None


def ingest(filename: str, data: bytes, doc_id: str, org_trn=None, org_name=None) -> dict:
    tables, text = read_tables(filename, data)
    parts, records = [], []
    for t in tables:
        kind, conf, why = classify(t, filename)
        recs = normalise(t, kind, doc_id, org_trn=org_trn) if kind not in ("unknown", "tax_invoice") else []
        parts.append({"table": t.name, "kind": kind, "confidence": conf, "why": why, "rows": len(t.rows),
                      "columns": [str(h) for h in t.headers], "mapped": [f for f in t.fields]})
        records.extend(recs)
    if not records and text:
        inv = parse_single_invoice(text, doc_id, filename, org_trn, org_name)
        if inv:
            records.append(inv)
            parts.append({"table": "document", "kind": "tax_invoice", "confidence": 0.9 if inv["titled"] else 0.6,
                          "why": ["laid out as a single invoice"], "rows": 1, "columns": [], "mapped": []})
    kinds = sorted({p["kind"] for p in parts if p["kind"] != "unknown"})
    return {"kinds": kinds or ["unknown"], "parts": parts, "records": records}
