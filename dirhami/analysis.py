"""Financial intelligence computed from the records: cash flow, revenue and spending,
receivables ageing, simple forecasting with every assumption stated, and a few health
indicators. Figures are only as good as the period they come from, and each result
says how much history it is based on.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from .money import ZERO, FxTable, q


def _d(s):
    return date.fromisoformat(s) if s else None


def analyse(records: list[dict], recon: dict, vat: dict, lang_period: str | None = None) -> dict:
    bank = sorted([r for r in records if r["kind"] == "bank" and r.get("amount") and r.get("date")], key=lambda r: (r["date"], r["id"]))
    ledger = [r for r in records if r["kind"] == "ledger" and r.get("amount")]
    sales = [r for r in records if r["kind"] == "sales_invoices" and not r.get("single")]
    fx = FxTable()
    out: dict = {"basis": {}}
    if not bank:
        out["empty"] = True
        return out
    first, last = _d(bank[0]["date"]), _d(bank[-1]["date"])
    days = (last - first).days + 1
    out["basis"] = {"from": first.isoformat(), "to": last.isoformat(), "days": days, "transactions": len(bank)}

    # Cash flow by week.
    weeks = defaultdict(lambda: {"in": ZERO, "out": ZERO})
    inflow = outflow = ZERO
    for r in bank:
        a = Decimal(r["amount"])
        wk = (_d(r["date"]) - timedelta(days=_d(r["date"]).weekday())).isoformat()
        if a > 0:
            weeks[wk]["in"] += a; inflow += a
        else:
            weeks[wk]["out"] += -a; outflow += -a
    out["cash_flow"] = [{"week": w, "in": str(q(v["in"])), "out": str(q(v["out"])), "net": str(q(v["in"] - v["out"]))} for w, v in sorted(weeks.items())]
    opening = None
    if bank[0].get("balance"):
        opening = Decimal(bank[0]["balance"]) - Decimal(bank[0]["amount"])
    closing = Decimal(bank[-1]["balance"]) if bank[-1].get("balance") else (opening + inflow - outflow if opening is not None else None)
    out["cash"] = {"opening": str(q(opening)) if opening is not None else None, "closing": str(q(closing)) if closing is not None else None,
                   "inflow": str(q(inflow)), "outflow": str(q(outflow)), "net": str(q(inflow - outflow))}
    # Balance check: does the statement's own running balance add up?
    breaks = []
    run = opening
    for r in bank:
        if run is None or not r.get("balance"):
            break
        run = run + Decimal(r["amount"])
        if q(run) != Decimal(r["balance"]):
            breaks.append({"record": r["id"], "expected": str(q(run)), "stated": r["balance"]})
            run = Decimal(r["balance"])
    out["balance_check"] = {"ok": not breaks, "breaks": breaks}

    # Spending by ledger account (money out), revenue by customer.
    spend = defaultdict(lambda: ZERO)
    for l in ledger:
        a = Decimal(l["amount"])
        if a < 0:
            spend[l.get("account") or "—"] += -a
    out["spend_by_account"] = [{"account": k, "amount": str(q(v))} for k, v in sorted(spend.items(), key=lambda kv: -kv[1])]
    rev = defaultdict(lambda: ZERO)
    total_rev = ZERO
    for s in sales:
        if s.get("net"):
            a = fx.convert(Decimal(s["net"]), s.get("currency") or "AED", _d(s.get("date"))).amount_aed
            rev[s.get("counterparty") or "—"] += a
            total_rev += a
    out["revenue_by_customer"] = [{"customer": k, "amount": str(q(v)), "share": str(q(v / total_rev * 100)) if total_rev else "0"}
                                  for k, v in sorted(rev.items(), key=lambda kv: -kv[1])]
    out["revenue_net"] = str(q(total_rev))

    # Receivables ageing at the period end.
    end = _d(recon.get("period_end")) or last
    buckets = {"current": ZERO, "1_30": ZERO, "31_60": ZERO, "61_90": ZERO, "over_90": ZERO}
    open_items = []
    ix = {r["id"]: r for r in records}
    for it in recon.get("receivables", []):
        if it.get("card_summary") or it["status"] not in ("unpaid", "short_paid"):
            continue
        inv = ix[it["invoice"]]
        amt = Decimal(it["difference_aed"])
        due = _d(inv.get("due_date")) or _d(inv.get("date"))
        late = (end - due).days if due else 0
        b = "current" if late <= 0 else "1_30" if late <= 30 else "31_60" if late <= 60 else "61_90" if late <= 90 else "over_90"
        buckets[b] += amt
        open_items.append({"invoice": inv["id"], "invoice_no": inv.get("invoice_no"), "customer": inv.get("counterparty"), "amount": str(amt),
                           "due_date": due.isoformat() if due else None, "days_late": max(0, late)})
    out["receivables_ageing"] = {k: str(q(v)) for k, v in buckets.items()}
    out["receivables_open"] = open_items
    ar_total = sum(buckets.values(), ZERO)

    # Recurring outflows: the same kind of payment seen in the period (salaries, rent, utilities).
    import re
    recurring, periodic = [], []
    for pattern, label in ((r"\bsalar(y|ies)\b|\bwps\b|\bpayroll\b", "salaries"), (r"\brent\b", "rent"), (r"\butilit(y|ies)\b", "utilities")):
        hits = [r for r in bank if re.search(pattern, (r.get("description") or "").lower()) and Decimal(r["amount"]) < 0]
        if not hits or label in [x["label"] for x in recurring + periodic]:
            continue
        item = {"label": label, "amount": str(q(sum((-Decimal(h["amount"]) for h in hits), ZERO))), "count": len(hits)}
        # Paid for a quarter or a year: it will not repeat next month.
        if any(re.search(r"\bq[1-4]\b|quarter|annual|yearly|سنوي|ربع", (h.get("description") or "").lower()) for h in hits):
            periodic.append(item)
        else:
            recurring.append(item)
    monthly_out = sum((Decimal(x["amount"]) for x in recurring), ZERO)
    # Rent in the demo is paid quarterly; a one-period view cannot know that, so it is said.
    payables_open = [it for it in recon.get("payables", []) if it["status"] == "unpaid"]
    ap_total = sum((Decimal(it["difference_aed"]) for it in payables_open), ZERO)
    vat_payable = Decimal(vat.get("return", {}).get("14", {}).get("vat", "0"))
    if closing is not None:
        f30 = closing + ar_total - ap_total - monthly_out - max(vat_payable, ZERO)
        out["forecast"] = {
            "horizon_days": 30, "starting_cash": str(q(closing)), "collections": str(q(ar_total)), "payables": str(q(ap_total)),
            "recurring_outflows": str(q(monthly_out)), "vat_payable": str(q(max(vat_payable, ZERO))), "ending_cash": str(q(f30)),
            "assumptions": [
                {"code": "assume_collect_all_open", "amount": str(q(ar_total))},
                {"code": "assume_pay_open_payables", "amount": str(q(ap_total))},
                {"code": "assume_recurring_repeat", "items": recurring},
                {"code": "assume_periodic_not_repeated", "items": periodic},
                {"code": "assume_vat_paid", "amount": str(q(max(vat_payable, ZERO)))},
                {"code": "assume_no_new_sales"},
                {"code": "limited_history", "days": days},
            ]}
    # Health indicators.
    invoiced = sum((Decimal(it["expected_aed"]) for it in recon.get("receivables", []) if not it.get("card_summary")), ZERO)
    collected = sum((Decimal(it["received_aed"]) for it in recon.get("receivables", []) if not it.get("card_summary")), ZERO)
    top_share = Decimal(out["revenue_by_customer"][0]["share"]) if out["revenue_by_customer"] else ZERO
    out["indicators"] = {
        "collection_rate": str(q(collected / invoiced * 100)) if invoiced else None,
        "top_customer_share": str(q(top_share)),
        "cash_cover_months": str(q(closing / monthly_out)) if closing is not None and monthly_out else None,
        "net_cash_flow": str(q(inflow - outflow)),
    }
    return out
