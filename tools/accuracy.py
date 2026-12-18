"""Accuracy test for the payment-run check, on real public data.

Croydon Council's own August 2026 payments (already paid) and September 2026 payment run are
loaded as in the demo. Then, in a TEST COPY only, real August payments are copied into the
September run as if someone were about to pay them again. Each copy is labelled with how it
was changed. Dirhami's rules (no AI) run on the test copy, and we count, for each kind of
change, how many copies were held, flagged for a check, or missed.

Control copies are planted too: real August payments copied with a NEW invoice number, as a
genuine second bill would look. Those should NOT be held; any that are count as false alarms.

Finally the untouched real files are checked, and everything held there is listed for a person
to look at. Whether those are real repeats is not known: nobody has confirmed them.

Run:  python3 tools/accuracy.py            (writes reports/accuracy-seed<N>.json; the written report is reports/accuracy.md)
"""
from __future__ import annotations

import json
import os
import random
import re
import sys
import time
from collections import defaultdict
from datetime import date, timedelta

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
for k in ("ANTHROPIC_API_KEY", "GEMINI_API_KEY", "GROQ_API_KEY", "DIRHAMI_LLM_KEY"):
    os.environ.pop(k, None)  # rules only: the measurement must not depend on a model

from dirhami import agent, ingest  # noqa: E402
from dirhami.payments import _supplier, _inv, _core  # noqa: E402

SEED = int(os.environ.get("ACC_SEED", "2026"))
PER_KIND = 40
HOLD = "hold_payment_already_paid"
FLAG = {"check_payment_before_paying", "payment_needs_review"}

KINDS = [
    # name, what it simulates, days after the first payment
    ("exact", "Same invoice, same amount, paid again in a new payment", 28),
    ("invoice_typed_differently", "Same invoice typed another way (lower case, spaces, dashes, leading zeros)", 28),
    ("invoice_with_letter", "Same invoice number with a letter added at the end (like VIVC0011640A)", 28),
    ("supplier_name_variant", "Same invoice, supplier name written differently (Ltd / Limited, capitals)", 28),
    ("no_invoice_number_close", "No invoice number on the repeat, same amount, within 30 days", 25),
    ("no_invoice_number_late", "No invoice number on the repeat, same amount, 40 days later", 40),
    ("amount_typo", "Same invoice, amount changed by a few pence (a typing slip)", 28),
    ("invoice_digit_swapped", "Same amount, two digits of the invoice number swapped (a typing slip)", 28),
]
CONTROL = ("control_new_bill", "Control: same supplier and amount but a NEW invoice number (a genuine second bill)", 28)


def load():
    folder = os.path.join(HERE, "demo", "croydon")
    recs = []
    for fn in sorted(os.listdir(folder)):
        if not fn.endswith(".csv"):
            continue
        to_pay = "payment-run" in fn
        with open(os.path.join(folder, fn), "rb") as fh:
            d = ingest.ingest(fn, fh.read(), fn[:8])
        for i, r in enumerate(d["records"]):
            r["id"], r["doc_name"] = f"{'s' if to_pay else 'a'}{i}", fn
            if to_pay:
                r["to_pay"] = True
            recs.append(r)
    return recs


def invoices(recs):
    """Paid August invoices, each with all its lines (an invoice can have several lines)."""
    g = defaultdict(list)
    for r in recs:
        if not r.get("to_pay"):
            g[(_supplier(r), str(r.get("reference")), _inv(r))].append(r)
    out = []
    for (sup, ref, inv), rows in g.items():
        amt = sum(float(r["amount"]) for r in rows)
        if sup and inv and amt >= 100 and "redacted" not in sup:
            out.append(rows)
    return out


def typed_differently(inv: str, rnd) -> str:
    s = inv.lower() if inv.upper() == inv and re.search("[A-Za-z]", inv) else inv
    s = re.sub(r"(\d+)", lambda m: "00" + m.group(1), s, count=1)
    return " ".join(s[i:i + 4] for i in range(0, len(s), 4)) if rnd.random() < .5 else "-".join(s[i:i + 3] for i in range(0, len(s), 3))


def name_variant(n: str) -> str:
    if re.search(r"\blimited\b", n, re.I):
        return re.sub(r"\blimited\b", "LTD", n, flags=re.I).upper()
    if re.search(r"\bltd\b", n, re.I):
        return re.sub(r"\bltd\b", "Limited", n, flags=re.I).lower()
    return n.upper() + " LTD"


def swap_digits(inv: str) -> str | None:
    d = [i for i, c in enumerate(inv) if c.isdigit()]
    for a, b in zip(d, d[1:]):
        if b == a + 1 and inv[a] != inv[b]:
            return inv[:a] + inv[b] + inv[a] + inv[b + 1:]
    return None


def plant(kind, days, rows, n, rnd):
    """Copies of one real August invoice, changed as `kind` says, marked as about to be paid."""
    first = date.fromisoformat(rows[0]["date"])
    new_ref = f"TEST{n:05d}"
    out = []
    for j, r in enumerate(rows):
        c = {k: v for k, v in r.items() if k not in ("raw", "where")}
        c.update(id=f"t{n}_{j}", to_pay=True, reference=new_ref, doc_name="TEST COPY", date=str(first + timedelta(days=days)))
        inv = str(r.get("invoice_no") or "")
        if kind == "invoice_typed_differently":
            c["invoice_no"] = typed_differently(inv, rnd)
        elif kind == "invoice_with_letter":
            c["invoice_no"] = inv + "A"
        elif kind == "supplier_name_variant":
            c["counterparty"] = name_variant(r.get("counterparty") or "")
        elif kind.startswith("no_invoice_number"):
            c["invoice_no"] = ""
        elif kind == "amount_typo" and j == 0:
            c["amount"] = f"{float(r['amount']) + 0.03:.2f}"
        elif kind == "invoice_digit_swapped":
            c["invoice_no"] = swap_digits(inv)
        elif kind == "control_new_bill":
            c["invoice_no"] = f"NEWBILL{rnd.randint(100000, 999999)}"
        out.append(c)
    return out


def run(records):
    ctx = {"records": records, "documents": [{"id": "d", "kinds": ["payments"]}], "org": {}, "period_end": "2026-09-30", "lang": "en"}
    t = time.time()
    r = agent.analyse_engagement(ctx, "pay")
    return r, time.time() - t


def outcome(findings, ids):
    best = "missed"
    for f in findings:
        if set(f.get("records") or f.get("evidence_ids") or []) & ids or any(e.get("record_id") in ids for e in f.get("evidence") or []):
            if f["type"] == HOLD:
                return "held"
            if f["type"] in FLAG:
                best = "flagged"
    return best


def main():
    rnd = random.Random(SEED)
    base = load()
    pool = invoices(base)
    rnd.shuffle(pool)
    res = {"seed": SEED, "per_kind": PER_KIND, "kinds": {}, "real": {}}

    # The untouched real files first.
    r, secs = run([dict(x) for x in base])
    n_pay = sum(1 for x in base if x.get("to_pay"))
    real_f = [f for f in r["findings"] if f["type"] == HOLD or f["type"] in FLAG]
    res["real"] = {"to_pay": n_pay, "paid_before": len(base) - n_pay, "seconds": round(secs, 1), "held": [], "flagged": [],
                   "cleared": len(r.get("rejected") or [])}
    ix = {x["id"]: x for x in base}
    for f in real_f:
        rows = [ix[i] for i in (f.get("records") or []) if i in ix]
        item = {"supplier": f["facts"].get("party"), "amount": f["facts"].get("amount"), "invoice_numbers": f["facts"].get("invoice_numbers"),
                "reason": f["facts"].get("reason"), "rows": [f'{x["doc_name"]} row {(x.get("where") or {}).get("row")}' for x in rows]}
        res["real"]["held" if f["type"] == HOLD else "flagged"].append(item)

    used_sup = set()
    for kind, what, days in KINDS + [CONTROL]:
        picks, plants = [], []
        for rows in pool:
            sup = _supplier(rows[0])
            if sup in used_sup:
                continue
            inv = str(rows[0].get("invoice_no") or "")
            if kind == "invoice_with_letter" and not _core(inv):
                continue
            if kind == "invoice_digit_swapped" and not swap_digits(inv):
                continue
            if kind == "invoice_typed_differently" and not re.search(r"\d", inv):
                continue
            # A repeat with nothing to tie it to the first payment but the amount is only findable if
            # the supplier was not paid that same amount for other bills; keep the sample honest by not filtering that.
            used_sup.add(sup)
            n = len(plants)
            new = plant(kind, days, rows, len(res["kinds"]) * 1000 + len(picks), rnd)
            picks.append({"supplier": rows[0].get("counterparty"), "invoice_no": rows[0].get("invoice_no"),
                          "planted_invoice_no": new[0]["invoice_no"], "amount": round(sum(float(x["amount"]) for x in rows), 2),
                          "ids": [x["id"] for x in new]})
            plants += new
            if len(picks) == PER_KIND:
                break
        r, secs = run([dict(x) for x in base] + plants)
        counts = {"held": 0, "flagged": 0, "missed": 0}
        for p in picks:
            p["outcome"] = outcome(r["findings"], set(p["ids"]))
            counts[p["outcome"]] += 1
        res["kinds"][kind] = {"what": what, "days_after_first": days, "planted": len(picks), **counts, "seconds": round(secs, 1),
                              "examples": picks}
        print(f"{kind:28s} planted {len(picks):3d}  held {counts['held']:3d}  flagged {counts['flagged']:3d}  missed {counts['missed']:3d}  ({secs:.0f}s)", flush=True)

    os.makedirs(os.path.join(HERE, "reports"), exist_ok=True)
    with open(os.path.join(HERE, "reports", f"accuracy-seed{SEED}.json"), "w") as fh:
        json.dump(res, fh, indent=1, default=str)
    print("real files:", {k: (len(v) if isinstance(v, list) else v) for k, v in res["real"].items()})


if __name__ == "__main__":
    main()
