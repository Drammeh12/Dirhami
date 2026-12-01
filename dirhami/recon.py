"""Reconciliation intelligence: deterministic matching across financial sources.

Each match records the rule that made it, so a person can always see why two records
were paired. Matching is one-to-one and greedy by a fixed score, so the same input
always gives the same answer.
"""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

from .money import ZERO, FxTable, q

REF = re.compile(r"\b([A-Z]{1,6}(?:-[A-Z]{1,5})?-?\d{2,}(?:-\d+)*)\b")
NUM = re.compile(r"\b(\d{4,})\b")
SUFFIX = re.compile(r"\b(l\.?l\.?c|llc|fze|fzco|fz llc|ltd|limited|gmbh|sarl|sa|co|company|est|establishment|plc|inc|group|the)\b")


def refs(rec: dict) -> set[str]:
    text = " ".join(str(rec.get(k) or "") for k in ("reference", "invoice_no", "description", "payout"))
    out = set()
    for m in REF.findall(text.upper()):
        out.add(m)
        tail = re.findall(r"\d{4,}", m)
        if tail:
            out.add(tail[-1])
    out.update(NUM.findall(text))
    return out


STOP = {"and", "for", "from", "the", "transfer", "payment", "direct", "debit", "credit", "inward", "outward", "swift", "card",
        "purchase", "cheque", "receipt", "invoice", "settlement", "via", "with", "october", "november", "december", "usd", "aed"}


def name_tokens(s: str) -> set[str]:
    s = SUFFIX.sub(" ", (s or "").lower())
    return {t for t in re.findall(r"[a-z؀-ۿ]{3,}", s) if t not in STOP}


def name_sim(a: str, b: str) -> float:
    """Share of the shorter name's words found in the other: a bank line such as
    'Direct debit City Utilities electricity' fully contains the party 'City Utilities'."""
    ta, tb = name_tokens(a), name_tokens(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / min(len(ta), len(tb))


def _d(s) -> date | None:
    return date.fromisoformat(s) if s else None


def _gap(a, b) -> int:
    da, db = _d(a.get("date")), _d(b.get("date"))
    return abs((da - db).days) if da and db else 999


def _amt(rec, key="amount") -> Decimal:
    v = rec.get(key)
    return Decimal(v) if v not in (None, "") else ZERO


def _who(rec) -> str:
    return " ".join(str(rec.get(k) or "") for k in ("counterparty", "description"))


# ---------------------------------------------------------------- bank vs ledger
def bank_vs_ledger(bank: list[dict], ledger: list[dict]) -> dict:
    pairs = []
    for b in bank:
        for l in ledger:
            ab, al = _amt(b), _amt(l)
            if ab == 0 or al == 0 or (ab > 0) != (al > 0):
                continue
            shared = refs(b) & refs(l)
            gap = _gap(b, l)
            sim = name_sim(_who(b), _who(l))
            if ab == al:
                if shared:
                    pairs.append((300 - gap, "reference_and_amount", b, l, gap))
                elif gap <= 5:
                    pairs.append((200 - gap + int(20 * sim), "amount_and_date", b, l, gap))
                elif gap <= 15 and sim >= 0.25:
                    pairs.append((100 - gap, "amount_date_gap", b, l, gap))
    pairs.sort(key=lambda p: (-p[0], p[2]["id"], p[3]["id"]))
    used_b, used_l, matched = set(), set(), []
    for score, rule, b, l, gap in pairs:
        if b["id"] in used_b or l["id"] in used_l:
            continue
        used_b.add(b["id"]); used_l.add(l["id"])
        matched.append({"bank": b["id"], "ledger": l["id"], "rule": rule, "date_gap": gap, "amount": str(_amt(b))})
    # Same reference, different amount: a recording error or a partial payment.
    mismatched = []
    cand = []
    for b in bank:
        if b["id"] in used_b:
            continue
        for l in ledger:
            if l["id"] in used_l:
                continue
            ab, al = _amt(b), _amt(l)
            if ab == 0 or al == 0 or (ab > 0) != (al > 0):
                continue
            shared = refs(b) & refs(l)
            if shared and _gap(b, l) <= 15:
                cand.append((-_gap(b, l), b, l, sorted(shared)))
    cand.sort(key=lambda c: (-c[0], c[1]["id"], c[2]["id"]))
    for _, b, l, shared in cand:
        if b["id"] in used_b or l["id"] in used_l:
            continue
        used_b.add(b["id"]); used_l.add(l["id"])
        mismatched.append({"bank": b["id"], "ledger": l["id"], "rule": "reference_amount_differs", "shared": shared,
                           "bank_amount": str(_amt(b)), "ledger_amount": str(_amt(l)), "difference": str(q(_amt(b) - _amt(l)))})
    bank_total = sum((_amt(b) for b in bank), ZERO)
    ledger_total = sum((_amt(l) for l in ledger), ZERO)
    return {"matched": matched, "mismatched": mismatched,
            "bank_only": [b["id"] for b in bank if b["id"] not in used_b],
            "ledger_only": [l["id"] for l in ledger if l["id"] not in used_l],
            "bank_net_movement": str(q(bank_total)), "ledger_net_movement": str(q(ledger_total)),
            "difference": str(q(bank_total - ledger_total))}


# ---------------------------------------------------------------- invoices vs payments
def _is_card_summary(inv) -> bool:
    return str(inv.get("invoice_no", "")).upper().startswith("POS") or "card sales" in str(inv.get("counterparty", "")).lower()


def _expected_aed(inv, fx: FxTable):
    gross = _amt(inv, "gross")
    conv = fx.convert(gross, inv.get("currency") or "AED", _d(inv.get("date")))
    return conv


def _tolerance(inv, expected: Decimal) -> Decimal:
    if (inv.get("currency") or "AED") == "AED":
        return Decimal("0.01")
    return max(Decimal("5.00"), q(expected * Decimal("0.005")))


def invoices_vs_payments(invoices: list[dict], bank: list[dict], fx: FxTable, side: str, period_end: date | None,
                         claimed: set | None = None) -> dict:
    """side='sales': bank credits pay customer invoices. side='purchases': bank debits pay suppliers."""
    claimed = claimed if claimed is not None else set()
    sign = 1 if side == "sales" else -1
    pool = [b for b in bank if (_amt(b) > 0 if sign > 0 else _amt(b) < 0)]
    results = []
    # Pass 1: payments that quote the invoice number. Pass 2: same party and same amount.
    by_inv = {}
    for inv in invoices:
        if _is_card_summary(inv):
            continue
        no = str(inv.get("invoice_no") or "").upper()
        if not no:
            continue
        hits = [b for b in pool if b["id"] not in claimed and no in refs(b)]
        for b in hits:
            claimed.add(b["id"])
        by_inv[inv["id"]] = [(b, "invoice_reference") for b in hits]
    for inv in invoices:
        if _is_card_summary(inv) or by_inv.get(inv["id"]):
            continue
        conv = _expected_aed(inv, fx)
        best = None
        for b in pool:
            if b["id"] in claimed:
                continue
            if abs(abs(_amt(b)) - conv.amount_aed) <= _tolerance(inv, conv.amount_aed) and name_sim(_who(b), inv.get("counterparty", "")) >= 0.34:
                di, db = _d(inv.get("date")), _d(b.get("date"))
                if di and db and (db - di).days < -3:
                    continue
                if best is None or _gap(b, inv) < _gap(best, inv):
                    best = b
        if best:
            claimed.add(best["id"])
            by_inv[inv["id"]] = [(best, "party_and_amount")]
    for inv in invoices:
        conv = _expected_aed(inv, fx)
        expected = conv.amount_aed
        if _is_card_summary(inv):
            results.append({"invoice": inv["id"], "card_summary": True, "expected_aed": str(expected), "conversion": conv.as_dict()})
            continue
        pays = by_inv.get(inv["id"], [])
        received = q(sum((abs(_amt(b)) for b, _ in pays), ZERO))
        diff = q(expected - received)
        tol = _tolerance(inv, expected)
        gross = _amt(inv, "gross")
        if not pays:
            status = "unpaid"
        elif abs(diff) <= tol:
            status = "paid" if abs(diff) <= Decimal("0.01") else "paid_fx_difference"
        elif diff > 0:
            status = "short_paid"
        else:
            # Paid more than once at the full amount is a duplicate, not an overpayment.
            each_full = all(abs(abs(_amt(b)) - expected) <= tol for b, _ in pays)
            status = "duplicate_payment" if len(pays) > 1 and each_full else "overpaid"
        due = _d(inv.get("due_date"))
        overdue = bool(status in ("unpaid", "short_paid") and due and period_end and due < period_end)
        results.append({"invoice": inv["id"], "invoice_no": inv.get("invoice_no"), "counterparty": inv.get("counterparty"),
                        "currency": inv.get("currency"), "gross": str(gross), "expected_aed": str(expected),
                        "conversion": conv.as_dict(), "received_aed": str(received), "difference_aed": str(diff),
                        "tolerance": str(tol), "status": status, "overdue": overdue,
                        "payments": [{"bank": b["id"], "rule": rule, "amount": str(abs(_amt(b))), "date": b.get("date")} for b, rule in pays]})
    return {"items": results, "claimed": sorted(claimed)}


# ---------------------------------------------------------------- payment provider vs bank
def provider_vs_bank(provider: list[dict], bank: list[dict], claimed: set) -> dict:
    out, fees = [], ZERO
    credits = [b for b in bank if _amt(b) > 0]
    for p in provider:
        net = _amt(p, "net")
        fees += _amt(p, "fees")
        pid = str(p.get("payout") or p.get("reference") or "").upper()
        hit, rule = None, None
        for b in credits:
            if b["id"] in claimed:
                continue
            if pid and pid in refs(b) and _amt(b) == net:
                hit, rule = b, "payout_reference"
                break
        if not hit:
            for b in credits:
                if b["id"] not in claimed and _amt(b) == net and _gap(b, p) <= 3:
                    hit, rule = b, "amount_and_date"
                    break
        if hit:
            claimed.add(hit["id"])
        out.append({"payout": p["id"], "payout_id": pid, "net": str(net), "gross": str(_amt(p, "gross")), "fees": str(_amt(p, "fees")),
                    "bank": hit["id"] if hit else None, "rule": rule, "status": "received" if hit else "missing"})
    gross_total = q(sum((_amt(p, "gross") for p in provider), ZERO))
    return {"items": out, "fees_total": str(q(fees)), "gross_total": str(gross_total)}


# ---------------------------------------------------------------- documents against registers
def compare_documents(singles: list[dict], registers: list[dict]) -> list[dict]:
    """Check a scanned/PDF invoice against the same invoice in a register, field by field."""
    out = []
    by_no = {}
    for r in registers:
        by_no.setdefault(str(r.get("invoice_no") or "").upper(), []).append(r)
    for s in singles:
        no = str(s.get("invoice_no") or "").upper()
        matches = by_no.get(no, [])
        if not matches:
            out.append({"document": s["id"], "invoice_no": s.get("invoice_no"), "register": None, "differences": [], "status": "not_in_register"})
            continue
        r = matches[0]
        diffs = []
        for f in ("gross", "net", "vat"):
            if s.get(f) not in (None, "") and r.get(f) not in (None, "") and Decimal(s[f]) != Decimal(r[f]):
                diffs.append({"field": f, "document": s[f], "register": r[f]})
        if s.get("date") and r.get("date") and s["date"] != r["date"]:
            diffs.append({"field": "date", "document": s["date"], "register": r["date"]})
        out.append({"document": s["id"], "invoice_no": s.get("invoice_no"), "register": r["id"], "differences": diffs,
                    "status": "consistent" if not diffs else "differs",
                    "document_has_trn": bool(s.get("supplier_trn") if r["kind"] == "purchase_invoices" else s.get("customer_trn") or s.get("trn")),
                    "titled_tax_invoice": bool(s.get("titled"))})
    return out


# ---------------------------------------------------------------- payments with no support
ROUTINE = re.compile(r"salary|salaries|wps|payroll|bank charge|charges|fee|commission|راتب|رواتب|رسوم|salaire|frais", re.I)


def unsupported_payments(bank: list[dict], claimed: set, purchases: list[dict]) -> list[str]:
    out = []
    for b in bank:
        if _amt(b) >= 0 or b["id"] in claimed:
            continue
        if ROUTINE.search(_who(b)):
            continue
        # A purchase invoice from the same party with the same amount supports it.
        if any(name_sim(_who(b), p.get("counterparty", "")) >= 0.34 and abs(_amt(b)) == _amt(p, "gross") for p in purchases):
            continue
        out.append(b["id"])
    return out


# ---------------------------------------------------------------- one call for everything
def reconcile(records: list[dict], period_end: date | None = None) -> dict:
    by = lambda k: [r for r in records if r["kind"] == k]  # noqa: E731
    bank, ledger, provider = by("bank"), by("ledger"), by("provider")
    singles = [r for r in records if r.get("single")]
    sales = [r for r in by("sales_invoices") if not r.get("single")]
    purchases = [r for r in by("purchase_invoices") if not r.get("single")]
    # A single invoice with no register entry still counts as an invoice.
    reg_nos = {str(r.get("invoice_no") or "").upper() for r in sales + purchases}
    for s in singles:
        if str(s.get("invoice_no") or "").upper() not in reg_nos:
            (sales if s["kind"] == "sales_invoices" else purchases).append(s)
    fx = FxTable()
    for r in by("fx"):
        if r.get("rate") and r.get("date"):
            fx.add(r["currency"], _d(r["date"]), Decimal(r["rate"]), "rate table")
    if period_end is None:
        ds = [_d(r["date"]) for r in records if r.get("date")]
        period_end = max(ds) if ds else None
    claimed: set = set()
    recv = invoices_vs_payments(sales, bank, fx, "sales", period_end, claimed)
    pay = invoices_vs_payments(purchases, bank, fx, "purchases", period_end, claimed)
    prov = provider_vs_bank(provider, bank, claimed)
    card = None
    pos = [s for s in sales if _is_card_summary(s)]
    if pos and provider:
        pos_total = q(sum((_amt(s, "gross") for s in pos), ZERO))
        card = {"invoices": [s["id"] for s in pos], "register_gross": str(pos_total), "provider_gross": prov["gross_total"],
                "difference": str(q(pos_total - Decimal(prov["gross_total"])))}
    # Duplicate invoice numbers inside one register.
    dup_inv = []
    for group in (sales, purchases):
        seen = {}
        for r in group:
            key = (str(r.get("invoice_no") or "").upper(), str(r.get("counterparty") or "").lower())
            if key[0]:
                seen.setdefault(key, []).append(r["id"])
        dup_inv += [ids for ids in seen.values() if len(ids) > 1]
    return {
        "period_end": period_end.isoformat() if period_end else None,
        "bank_vs_ledger": bank_vs_ledger(bank, ledger) if bank and ledger else None,
        "receivables": recv["items"], "payables": pay["items"],
        "provider": prov if provider else None, "card_sales": card,
        "documents": compare_documents(singles, by("sales_invoices") + by("purchase_invoices")),
        "unsupported_payments": unsupported_payments(bank, claimed, purchases),
        "duplicate_invoice_numbers": dup_inv,
        "counts": {k: len(by(k)) for k in ("bank", "ledger", "sales_invoices", "purchase_invoices", "provider", "fx")},
    }
