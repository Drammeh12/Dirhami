"""Duplicate and suspicious supplier payments in a payments register.

A payments register is the list of what an organisation paid its suppliers: date,
supplier, amount, often an invoice number and a transaction number. Public bodies
publish these (for example UK councils' "payments over £500"), and every finance team
keeps one. The checks here are deterministic code; no figure comes from a language model.

Three steps, each owned by a different agent:
  candidates()  the Discrepancy agent proposes payments that may have been made twice;
  verify()      the Verifier agent re-reads the original rows and confirms, downgrades or rejects;
  recurrence()  when the Verifier asks, the Discrepancy agent checks the whole register
                for a regular pattern (rent, licences) that would explain a repeat.

Nothing is called fraud. A finding is "likely duplicate", "possible issue" or
"needs human review", and every one points to the exact rows it rests on.
"""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import date
from decimal import Decimal

from .money import ZERO, q

WINDOW_DAYS = 30          # two equal payments to one supplier this close together are worth a look
MIN_AMOUNT = Decimal("100")
RECURRING_WORDS = ("rent", "lease", "licence", "license", "subscription", "contract", "grant", "salary", "salaries", "wages",
                   "utilities", "electricity", "water", "gas", "rates", "monthly", "instalment", "installment", "retainer",
                   "maintenance", "service charge", "insurance", "pension", "loan", "allowance", "fostering", "placement",
                   "إيجار", "اشتراك", "رسوم شهرية", "راتب")


def _supplier(r: dict) -> str:
    s = (r.get("counterparty") or r.get("description") or "").lower()
    s = re.sub(r"\b(ltd|limited|llc|l\.l\.c|plc|inc|co|company|the|fze|fzco)\b", " ", s)
    return re.sub(r"[^a-z0-9؀-ۿ]+", "", s)


def _inv(r: dict) -> str:
    """An invoice number as it would be typed: case, spaces, dashes and leading zeros ignored."""
    v = re.sub(r"[^A-Za-z0-9]", "", str(r.get("invoice_no") or "")).upper()
    return re.sub(r"(?<![0-9])0+(?=[0-9])", "", v)


def _amt(r: dict) -> Decimal:
    try:
        return q(Decimal(str(r.get("amount") or "0")))
    except Exception:  # noqa: BLE001 - an unreadable amount is simply not compared
        return ZERO


def _d(r: dict) -> date | None:
    try:
        return date.fromisoformat(r["date"]) if r.get("date") else None
    except ValueError:
        return None


def _text(r: dict) -> str:
    return " ".join(str(r.get(k) or "") for k in ("description", "category", "counterparty")).lower()


def payments(records: list[dict]) -> list[dict]:
    return [r for r in records if r.get("kind") == "payments"]


def candidates(records: list[dict]) -> list[dict]:
    """Groups of payments that may be the same bill paid more than once."""
    pays = [r for r in payments(records) if _amt(r) > 0]
    out, used = [], set()
    # 1. The same invoice paid more than once to the same supplier.
    by_inv = defaultdict(list)
    for r in pays:
        if _inv(r):
            by_inv[(_supplier(r), _inv(r))].append(r)
    for (sup, inv), rows in by_inv.items():
        if len(rows) < 2 or not sup:
            continue
        rows = sorted(rows, key=lambda r: (r.get("date") or "", r["id"]))
        out.append({"rule": "same_invoice", "records": [r["id"] for r in rows], "supplier": rows[0].get("counterparty"),
                    "invoice_no": rows[0].get("invoice_no"), "invoice_numbers": sorted({str(r.get("invoice_no")) for r in rows}),
                    "amounts": [str(_amt(r)) for r in rows], "dates": [r.get("date") for r in rows]})
        used.update(r["id"] for r in rows)
    # 2. The same amount to the same supplier within a short time, with no shared invoice number.
    by_amt = defaultdict(list)
    for r in pays:
        if r["id"] not in used and _amt(r) >= MIN_AMOUNT and _supplier(r):
            by_amt[(_supplier(r), _amt(r))].append(r)
    for (sup, amt), rows in by_amt.items():
        rows = sorted(rows, key=lambda r: (r.get("date") or "", r["id"]))
        for a, b in zip(rows, rows[1:]):
            da, db = _d(a), _d(b)
            if da and db and 0 <= (db - da).days <= WINDOW_DAYS:
                out.append({"rule": "same_amount_close_dates", "records": [a["id"], b["id"]], "supplier": a.get("counterparty"),
                            "invoice_no": a.get("invoice_no") or b.get("invoice_no") or "", "invoice_numbers": sorted({str(x.get("invoice_no") or "") for x in (a, b)} - {""}),
                            "amounts": [str(amt), str(amt)], "dates": [a.get("date"), b.get("date")], "days_apart": (db - da).days})
    return out


def recurrence(records: list[dict], cand: dict) -> dict:
    """Does this supplier receive this same amount regularly across the register? Three or more
    payments roughly a month apart look like rent or a licence, not a mistake."""
    ix = {r["id"]: r for r in records}
    first = ix[cand["records"][0]]
    sup, amt = _supplier(first), _amt(first)
    same = sorted((r for r in payments(records) if _supplier(r) == sup and _amt(r) == amt and _d(r)), key=lambda r: r["date"])
    gaps = [(_d(b) - _d(a)).days for a, b in zip(same, same[1:])]
    regular = len(same) >= 3 and gaps and all(20 <= g <= 40 for g in gaps)
    return {"occurrences": len(same), "gaps": gaps, "regular": bool(regular)}


def verify(records: list[dict], cand: dict) -> dict:
    """The Verifier's independent look at one candidate, from the original rows only.
    Returns a verdict and the reason, or a question for the Discrepancy agent."""
    ix = {r["id"]: r for r in records}
    rows = [ix.get(i) for i in cand["records"]]
    if any(r is None for r in rows):
        return {"verdict": "rejected", "reason": "evidence_missing"}
    # The amounts claimed must be the amounts in the original rows, read again from the raw cells.
    for r, a in zip(rows, cand["amounts"]):
        if _amt(r) != Decimal(a):
            return {"verdict": "rejected", "reason": "amount_does_not_match_source"}
    amts = {_amt(r) for r in rows}
    sup = _supplier(rows[0])
    # A refund or credit of the same amount to the same supplier cancels the repeat.
    refunds = [r for r in payments(records) if _supplier(r) == sup and _amt(r) < 0 and -_amt(r) in amts]
    if refunds:
        return {"verdict": "rejected", "reason": "refunded", "refunds": [r["id"] for r in refunds]}
    if cand["rule"] == "same_invoice":
        if len(amts) > 1:
            # Different amounts on one invoice number: usually one invoice split across budgets.
            return {"verdict": "rejected", "reason": "split_across_lines"}
        if any(w in _text(r) for r in rows for w in RECURRING_WORDS):
            return {"verdict": "needs_human_review", "reason": "looks_regular"}
        same_typed = len({str(r.get("invoice_no")) for r in rows}) == 1
        return {"verdict": "likely_duplicate", "reason": "same_invoice_same_amount" if same_typed else "same_invoice_typed_differently"}
    # Same amount, close dates, no shared invoice: ask whether it is a regular payment before deciding.
    if "recurrence" not in cand:
        return {"verdict": "ask", "question": "is_it_recurring"}
    if cand["recurrence"]["regular"]:
        return {"verdict": "rejected", "reason": "regular_payment"}
    if any(w in _text(r) for r in rows for w in RECURRING_WORDS):
        return {"verdict": "needs_human_review", "reason": "looks_regular"}
    return {"verdict": "possible_issue", "reason": "same_amount_close_dates"}


VERDICT_TYPE = {"likely_duplicate": ("likely_duplicate_payment", "high", "likely"),
                "possible_issue": ("possible_duplicate_payment", "medium", "possible"),
                "needs_human_review": ("payment_needs_review", "low", "possible")}


def to_finding(records: list[dict], cand: dict, v: dict, make, ev) -> dict:
    """A finding the rest of Dirhami understands, built from a verified candidate."""
    ix = {r["id"]: r for r in records}
    rows = [ix[i] for i in cand["records"]]
    kind, sev, conf = VERDICT_TYPE[v["verdict"]]
    extra = _amt(rows[-1])  # the money at stake is the repeat, not the first payment
    cur = rows[0].get("currency") or "AED"
    facts = {"party": cand.get("supplier") or "", "invoice_no": cand.get("invoice_no") or "—", "amount": str(extra), "count": len(rows),
             "payment_dates": cand["dates"], "payment_refs": [r.get("reference") or r.get("invoice_no") or "" for r in rows],
             "currency": cur, "rule": cand["rule"], "reason": v["reason"], "days": cand.get("days_apart"),
             "invoice_numbers": ", ".join(cand.get("invoice_numbers") or []) or "—"}
    f = make(kind, sev, extra, [r["id"] for r in rows], [ev(r, "payment") for r in rows], facts,
             "check_payment_and_recover" if v["verdict"] != "needs_human_review" else "confirm_payment_is_regular",
             letter="duplicate_payment_refund" if v["verdict"] == "likely_duplicate" else None, confidence=conf, party=cand.get("supplier"))
    f["verdict"] = v["verdict"]
    f["verified_by"] = "verifier"
    return f
