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
from functools import lru_cache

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
    return _amount(str(r.get("amount") or "0"))


@lru_cache(maxsize=50000)
def _amount(text: str) -> Decimal:
    try:
        return q(Decimal(text))
    except Exception:  # noqa: BLE001 - an unreadable amount is simply not compared
        return ZERO


def _d(r: dict) -> date | None:
    try:
        return date.fromisoformat(r["date"]) if r.get("date") else None
    except ValueError:
        return None


def _text(r: dict) -> str:
    return " ".join(str(r.get(k) or "") for k in ("description", "category", "counterparty")).lower()


WITHHELD = {"redacted", "withheld", "personal data", "redacted personal data"}
MONTH_WORDS = {"jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3, "apr": 4, "april": 4, "may": 5,
               "jun": 6, "june": 6, "jul": 7, "july": 7, "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9,
               "oct": 10, "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12}


def payments(records: list[dict]) -> list[dict]:
    return [r for r in records if r.get("kind") == "payments"]


class Register:
    """One pass over the register: supplier keys worked out once, and invoice lines grouped.

    Published registers list one row per invoice line. Lines with the same supplier, payment
    number and invoice number are one payment of one invoice, so they are added together
    before anything is compared."""

    def __init__(self, records: list[dict]):
        self._batch = None
        self.rows = payments(records)
        self.ix = {r["id"]: r for r in records}
        self.sup = {r["id"]: _supplier(r) for r in self.rows}
        self.by_sup = defaultdict(list)
        for r in self.rows:
            self.by_sup[self.sup[r["id"]]].append(r)
        groups = defaultdict(list)
        for r in self.rows:
            groups[(self.sup[r["id"]], str(r.get("reference") or r["id"]), _inv(r))].append(r)
        self.items = []
        self.by_amount = defaultdict(list)
        for (sup, ref, inv), rs in groups.items():
            rs = sorted(rs, key=lambda r: r["id"])
            self.items.append({"ids": [r["id"] for r in rs], "sup": sup, "ref": ref if rs[0].get("reference") else "",
                               "to_pay": any(r.get("to_pay") for r in rs),
                               "inv": inv, "invoice_no": rs[0].get("invoice_no") or "", "amount": q(sum((_amt(r) for r in rs), ZERO)),
                               "date": rs[0].get("date"), "party": rs[0].get("counterparty") or "", "rows": rs})
            self.by_amount[(sup, self.items[-1]["amount"])].append(self.items[-1])

    @property
    def batch(self) -> bool:
        """True when some payments are marked "to be paid": then only those are checked, against everything paid before."""
        if self._batch is None:
            self._batch = any(it["to_pay"] for it in self.items)
        return self._batch

    def withheld(self, sup: str) -> bool:
        return not sup or sup in {re.sub(r"[^a-z0-9]+", "", w) for w in WITHHELD}


def _core(invoice_no) -> str:
    """The longest run of digits in an invoice number, if it is long enough to identify a bill
    (five digits or more, and not just a year)."""
    runs = [r for r in re.findall(r"\d+", str(invoice_no or "")) if not _is_date(r)]
    run = max(runs, key=len, default="").lstrip("0")
    return run if len(run) >= 5 else ""


def _extra_numbers(invoice_no, core: str) -> set[str]:
    """Parts of an invoice number, other than its main number, that carry digits of their own."""
    rest = re.sub(r"0*" + re.escape(core), " ", str(invoice_no or ""), count=1) if core else str(invoice_no or "")
    return {t for t in re.split(r"[\s/|,;]+", rest) if re.search(r"\d", t)}


def _is_date(digits: str) -> bool:
    """"12102026" or "061026" in an invoice number is a date, which many unrelated bills share."""
    def ok(y, m, d):
        try:
            date(y, m, d)
            return True
        except ValueError:
            return False
    if len(digits) == 8:
        a, b = digits, digits
        return (2015 <= int(a[4:]) <= 2035 and ok(int(a[4:]), int(a[2:4]), int(a[:2]))) or \
               (2015 <= int(b[:4]) <= 2035 and ok(int(b[:4]), int(b[4:6]), int(b[6:])))
    if len(digits) == 6:
        return (15 <= int(digits[4:]) <= 35 and ok(2000 + int(digits[4:]), int(digits[2:4]), int(digits[:2]))) or \
               (15 <= int(digits[:2]) <= 35 and ok(2000 + int(digits[:2]), int(digits[2:4]), int(digits[4:])))
    return False


def _drop_end_letter(inv: str) -> str:
    """"VIVC0011640A" -> "VIVC0011640": a re-issued bill often gets one letter added at the end."""
    return inv[:-1] if len(inv) >= 5 and inv[-1].isalpha() and inv[-2].isdigit() else inv


def _one_swap_apart(a: str, b: str) -> bool:
    """True when two invoice numbers differ only by two neighbouring characters swapped ("PKM2912" / "PKM9212"):
    a common typing slip. Numbers that differ in any other way (12345 / 12346) are treated as different bills."""
    if len(a) != len(b) or len(a) < 4 or a == b:
        return False
    d = [i for i in range(len(a)) if a[i] != b[i]]
    return len(d) == 2 and d[1] == d[0] + 1 and a[d[0]] == b[d[1]] and a[d[1]] == b[d[0]]


PENNY_SLIP = Decimal("1.00")  # one invoice paid twice with amounts this close: probably a typing slip, not a part payment


def _months(item_or_row) -> set[int]:
    text = " ".join(str(item_or_row.get(k) or "") for k in ("invoice_no", "description")).lower()
    return {MONTH_WORDS[w] for w in re.findall(r"[a-z]+", text) if w in MONTH_WORDS}


def candidates(records: list[dict], reg: Register | None = None) -> list[dict]:
    """Groups of payments that may be the same bill paid more than once."""
    reg = reg or Register(records)
    items = [it for it in reg.items if it["amount"] > 0 and not reg.withheld(it["sup"])]
    out, used = [], set()

    def cand(rule, its, **extra):
        its = sorted(its, key=lambda it: (it["to_pay"], it["date"] or "", it["ids"][0]))  # payments not yet made come last
        return {"rule": rule, "records": [i for it in its for i in it["ids"]], "items": [it["ids"] for it in its],
                "supplier": its[0]["party"], "invoice_no": next((it["invoice_no"] for it in its if it["invoice_no"]), ""),
                "invoice_numbers": sorted({str(it["invoice_no"]) for it in its if it["invoice_no"]}),
                "amounts": [str(it["amount"]) for it in its], "dates": [it["date"] for it in its],
                "refs": [it["ref"] for it in its], "to_pay": [i for it in its if it["to_pay"] for i in it["ids"]], **extra}
    # 1. The same invoice paid in more than one payment to the same supplier.
    by_inv = defaultdict(list)
    for it in items:
        if it["inv"]:
            by_inv[(it["sup"], it["inv"])].append(it)
    for its in by_inv.values():
        if len({it["ref"] or it["ids"][0] for it in its}) < 2:
            continue
        out.append(cand("same_invoice", its))
        used.update(id(it) for it in its)
    # 2. One reference number written two ways ("310826 CROY" and "INV-310826-CSS"), in two payments.
    by_core = defaultdict(list)
    for it in items:
        if id(it) not in used and _core(it["invoice_no"]):
            by_core[(it["sup"], _core(it["invoice_no"]))].append(it)
    for its in by_core.values():
        if len({it["inv"] for it in its}) > 1 and len({it["ref"] or it["ids"][0] for it in its}) > 1:
            out.append(cand("same_reference_number", its))
            used.update(id(it) for it in its)
    # 3. The same amount to the same supplier in two different payments a short time apart.
    #    Proposed widely on purpose: the Verifier decides which of these are real.
    by_amt = defaultdict(list)
    for it in items:
        if id(it) not in used and it["amount"] >= MIN_AMOUNT:
            by_amt[(it["sup"], it["amount"])].append(it)
    for its in by_amt.values():
        its = sorted(its, key=lambda it: (it["date"] or "", it["ids"][0]))
        for a, b in zip(its, its[1:]):
            da, db = _d(a), _d(b)
            if a["ref"] and a["ref"] == b["ref"]:
                continue  # two invoices settled together in one payment were knowingly paid as two
            if da and db and 0 <= (db - da).days <= WINDOW_DAYS:
                out.append(cand("same_amount_close_dates", [a, b], days_apart=(db - da).days))
            elif reg.batch and (a["to_pay"] or b["to_pay"]) and da and db and abs((db - da).days) <= WINDOW_DAYS:
                out.append(cand("same_amount_close_dates", [a, b], days_apart=abs((db - da).days)))
    if reg.batch:
        # Before paying: only the payments about to be made matter, each against what was paid before.
        out = [c for c in out if c["to_pay"]]
    return out


def recurrence(records: list[dict], cand: dict, reg: Register | None = None) -> dict:
    """Is this a regular payment? Either the supplier receives this same amount roughly monthly
    across the register, or the invoices themselves name different months (October rent,
    November rent)."""
    reg = reg or Register(records)
    first = reg.ix[cand["records"][0]]
    sup, amt = _supplier(first), Decimal(cand["amounts"][0])
    same = sorted((it for it in reg.by_amount.get((sup, q(amt)), []) if it["date"]), key=lambda it: it["date"])
    gaps = [(date.fromisoformat(b["date"]) - date.fromisoformat(a["date"])).days for a, b in zip(same, same[1:])]
    by_gap = len(same) >= 3 and bool(gaps) and all(20 <= g <= 40 for g in gaps)
    months = [_months({"invoice_no": " ".join(str(reg.ix[i].get("invoice_no") or "") for i in ids),
                       "description": " ".join(str(reg.ix[i].get("description") or "") for i in ids)}) for ids in cand.get("items") or [[i] for i in cand["records"]]]
    by_month = all(len(m) == 1 for m in months) and len({next(iter(m)) for m in months}) == len(months)
    return {"occurrences": len(same), "gaps": gaps, "regular": bool(by_gap or by_month),
            "why": "invoices_name_different_months" if by_month else ("monthly_pattern" if by_gap else "")}


def verify(records: list[dict], cand: dict, reg: Register | None = None) -> dict:
    """The Verifier's independent look at one candidate, from the original rows only.
    Returns a verdict and the reason, or a question for the Discrepancy agent."""
    reg = reg or Register(records)
    groups = cand.get("items") or [[i] for i in cand["records"]]
    if any(i not in reg.ix for g in groups for i in g):
        return {"verdict": "rejected", "reason": "evidence_missing"}
    # The amounts claimed must be the amounts in the original rows, added up again from the raw cells.
    for g, a in zip(groups, cand["amounts"]):
        if q(sum((_amt(reg.ix[i]) for i in g), ZERO)) != Decimal(a):
            return {"verdict": "rejected", "reason": "amount_does_not_match_source"}
    rows = [reg.ix[i] for i in cand["records"]]
    amts = {Decimal(a) for a in cand["amounts"]}
    sup = _supplier(rows[0])
    # A refund or credit of the same amount to the same supplier cancels the repeat.
    refunds = [r for r in reg.by_sup.get(sup, []) if _amt(r) < 0 and -_amt(r) in amts]
    if refunds:
        return {"verdict": "rejected", "reason": "refunded", "refunds": [r["id"] for r in refunds]}
    if cand["rule"] == "same_reference_number":
        if "recurrence" not in cand:
            return {"verdict": "ask", "question": "is_it_recurring"}
        if cand["recurrence"]["regular"]:
            return {"verdict": "rejected", "reason": "regular_payment"}
        if len(amts) > 1:
            return {"verdict": "rejected", "reason": "different_amounts"}
        # The same number with one letter added at the end ("…-1666" and "…-1666A"): a re-issued bill, not a new one.
        if len({_drop_end_letter(_inv({"invoice_no": n})) for n in cand["invoice_numbers"]}) == 1:
            return {"verdict": "likely_duplicate", "reason": "same_invoice_letter_added"}
        # "288404 / 1060_AMA" and "288404 / INV31479JM1": a shared case number, each with its own
        # invoice number, so two bills. "VIVC0011640" and "VIVC0011640A": nothing else tells them apart.
        extra = [_extra_numbers(n, _core(n)) for n in cand["invoice_numbers"]]
        if len(extra) >= 2 and all(extra) and len({frozenset(e) for e in extra}) == len(extra):
            return {"verdict": "rejected", "reason": "different_invoice_numbers"}
        if any(extra):
            return {"verdict": "needs_human_review", "reason": "shared_case_number"}
        return {"verdict": "likely_duplicate", "reason": "same_invoice_typed_differently"}
    if cand["rule"] == "same_invoice":
        if len(amts) > 1:
            if max(amts) - min(amts) <= PENNY_SLIP and min(amts) >= MIN_AMOUNT:
                # Pence apart on one invoice: more likely a typing slip than a part payment. A person checks.
                return {"verdict": "needs_human_review", "reason": "amounts_pence_apart"}
            # Different amounts on one invoice number: usually one invoice split across budgets or part payments.
            return {"verdict": "rejected", "reason": "split_across_lines"}
        if any(w in _text(r) for r in rows for w in RECURRING_WORDS):
            return {"verdict": "needs_human_review", "reason": "looks_regular"}
        same_typed = len(set(cand["invoice_numbers"])) <= 1
        return {"verdict": "likely_duplicate", "reason": "same_invoice_same_amount" if same_typed else "same_invoice_typed_differently"}
    # Same amount, close dates, no shared invoice: ask whether it is a regular payment before deciding.
    if "recurrence" not in cand:
        return {"verdict": "ask", "question": "is_it_recurring"}
    if cand["recurrence"]["regular"]:
        return {"verdict": "rejected", "reason": "regular_payment"}
    if len(cand["invoice_numbers"]) >= 2 and len(cand["invoice_numbers"]) == len(groups):
        nums = [re.sub(r"[^A-Za-z0-9]", "", n).upper() for n in cand["invoice_numbers"]]  # as typed, zeros kept
        if any(_one_swap_apart(a, b) for i, a in enumerate(nums) for b in nums[i + 1:]):
            # "PKM2912" and "PKM9212": the same bill with two digits swapped when it was typed in. A person checks.
            return {"verdict": "needs_human_review", "reason": "invoice_numbers_one_slip_apart"}
        # Each payment carries its own invoice number: separate bills as far as the register shows.
        return {"verdict": "rejected", "reason": "different_invoice_numbers"}
    if any(w in _text(r) for r in rows for w in RECURRING_WORDS):
        return {"verdict": "needs_human_review", "reason": "looks_regular"}
    return {"verdict": "possible_issue", "reason": "same_amount_close_dates"}


VERDICT_TYPE = {"likely_duplicate": ("likely_duplicate_payment", "high", "likely"),
                "possible_issue": ("possible_duplicate_payment", "medium", "possible"),
                "needs_human_review": ("payment_needs_review", "low", "possible")}


BEFORE_TYPE = {"likely_duplicate": "hold_payment_already_paid", "possible_issue": "check_payment_before_paying",
               "needs_human_review": "payment_needs_review"}


def to_finding(records: list[dict], cand: dict, v: dict, make, ev) -> dict:
    """A finding the rest of Dirhami understands, built from a verified candidate."""
    ix = {r["id"]: r for r in records}
    rows = [ix[i] for i in cand["records"]]
    kind, sev, conf = VERDICT_TYPE[v["verdict"]]
    before = bool(cand.get("to_pay"))
    if before:
        kind = BEFORE_TYPE[v["verdict"]]
    extra = Decimal(cand["amounts"][-1])  # the money at stake is the repeat (or the payment not yet made), not the first payment
    cur = rows[0].get("currency") or "AED"
    facts = {"party": cand.get("supplier") or "", "invoice_no": cand.get("invoice_no") or "—", "amount": str(extra), "count": len(rows),
             "payment_dates": cand["dates"], "payment_refs": [x for x in (cand.get("refs") or []) if x] or [r.get("reference") or r.get("invoice_no") or "" for r in rows],
             "currency": cur, "rule": cand["rule"], "reason": v["reason"], "days": cand.get("days_apart"),
             "invoice_numbers": ", ".join(cand.get("invoice_numbers") or []) or "—", "before_paying": before,
             "paid_dates": [d for d, ids in zip(cand["dates"], cand.get("items") or []) if not set(ids) & set(cand.get("to_pay") or [])]}
    f = make(kind, sev, extra, [r["id"] for r in rows], [ev(r, "payment") for r in rows], facts,
             ("hold_payment" if before else "check_payment_and_recover") if v["verdict"] != "needs_human_review" else "confirm_payment_is_regular",
             letter="duplicate_payment_refund" if v["verdict"] == "likely_duplicate" and not before else None, confidence=conf, party=cand.get("supplier"))
    f["verdict"] = v["verdict"]
    f["verified_by"] = "verifier"
    return f
