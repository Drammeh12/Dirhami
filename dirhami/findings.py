"""Turn reconciliation and VAT results into findings a professional can act on.

Every finding says what was found, why it matters, which records support it, the
amounts involved (all computed, none estimated), a suggested next step, a review
status and, where a counterparty should be written to, the kind of letter that fits.
Unusual is never called fraud: such items are flagged for human investigation.
"""
from __future__ import annotations

import hashlib
import math
from datetime import date
from decimal import Decimal

from .money import ZERO, q

SEVERITY_BASE = {"high": 60, "medium": 35, "low": 12, "info": 4}


def _fid(*parts) -> str:
    return "f" + hashlib.sha1("|".join(map(str, parts)).encode()).hexdigest()[:10]


def _amount_points(amount: Decimal) -> int:
    a = abs(amount)
    return 0 if a <= 0 else min(25, int(round(5 * math.log10(float(a) + 1))))


def _ev(rec: dict, role: str) -> dict:
    return {"record": rec["id"], "role": role, "doc_id": rec.get("doc_id"), "doc_name": rec.get("doc_name"), "where": rec.get("where"),
            "date": rec.get("date"), "reference": rec.get("reference") or rec.get("invoice_no"),
            "amount": rec.get("amount") or rec.get("gross") or rec.get("net"), "currency": rec.get("currency"),
            "description": rec.get("description") or rec.get("counterparty")}


def _finding(kind, severity, amount, records, evidence, facts, next_step, letter=None, confidence="certain", factors=None, party=None):
    amount = q(Decimal(amount or 0))
    pts = SEVERITY_BASE[severity] + _amount_points(amount)
    fac = [{"code": "severity_" + severity, "points": SEVERITY_BASE[severity]}, {"code": "amount_size", "points": _amount_points(amount)}]
    for code, p in factors or []:
        pts += p
        fac.append({"code": code, "points": p})
    return {"id": _fid(kind, *sorted(records)), "type": kind, "severity": severity, "risk": min(100, pts), "risk_factors": fac,
            "amount_aed": str(amount), "records": sorted(set(records)), "evidence": evidence, "facts": {k: (str(v) if isinstance(v, Decimal) else v) for k, v in facts.items()},
            "next_step": next_step, "letter": letter, "confidence": confidence, "status": "open", "counterparty": party,
            "review": "needs_review"}


def build(records: list[dict], recon: dict, vat: dict, org: dict) -> list[dict]:
    ix = {r["id"]: r for r in records}
    out: list[dict] = []
    period_end = recon.get("period_end")
    covered = set()  # bank/ledger ids already explained by a more specific finding

    for it in recon.get("receivables", []):
        if it.get("card_summary"):
            continue
        inv = ix[it["invoice"]]
        pays = [ix[p["bank"]] for p in it["payments"]]
        ev = [_ev(inv, "invoice")] + [_ev(p, "bank_receipt") for p in pays]
        facts = {"invoice_no": it["invoice_no"], "party": it["counterparty"], "invoice_date": inv.get("date"), "due_date": inv.get("due_date"),
                 "expected": it["expected_aed"], "received": it["received_aed"], "difference": it["difference_aed"],
                 "currency": "AED", "original_currency": it["currency"], "original_amount": it["gross"],
                 "payment_refs": [p.get("reference") for p in pays], "payment_dates": [p.get("date") for p in pays], "period_end": period_end}
        st = it["status"]
        if st == "short_paid":
            out.append(_finding("underpayment", "high", it["difference_aed"], [inv["id"]] + [p["id"] for p in pays], ev, facts,
                                "contact_customer_shortfall", letter="underpayment_recovery", party=it["counterparty"],
                                factors=[("overdue", 8)] if it["overdue"] else None))
        elif st == "unpaid" and it["overdue"]:
            out.append(_finding("overdue_receivable", "medium", it["difference_aed"], [inv["id"]], ev, facts,
                                "send_payment_reminder", letter="outstanding_payment_claim", party=it["counterparty"], factors=[("overdue", 8)]))
        elif st == "unpaid":
            out.append(_finding("open_receivable", "info", it["difference_aed"], [inv["id"]], ev, facts, "monitor_receivable", party=it["counterparty"]))
        elif st == "overpaid":
            out.append(_finding("customer_overpayment", "medium", -Decimal(it["difference_aed"]), [inv["id"]] + [p["id"] for p in pays], ev, facts,
                                "confirm_overpayment_with_customer", letter="customer_account_reconciliation", party=it["counterparty"]))
        elif st == "paid_fx_difference":
            out.append(_finding("fx_difference", "low", abs(Decimal(it["difference_aed"])), [inv["id"]] + [p["id"] for p in pays], ev, facts,
                                "post_fx_difference", party=it["counterparty"]))

    for it in recon.get("payables", []):
        inv = ix[it["invoice"]]
        pays = [ix[p["bank"]] for p in it["payments"]]
        ev = [_ev(inv, "supplier_invoice")] + [_ev(p, "bank_payment") for p in pays]
        facts = {"invoice_no": it["invoice_no"], "party": it["counterparty"], "invoice_date": inv.get("date"), "invoice_amount": it["expected_aed"],
                 "paid": it["received_aed"], "difference": str(abs(Decimal(it["difference_aed"]))), "currency": "AED",
                 "payment_refs": [p.get("reference") for p in pays], "payment_dates": [p.get("date") for p in pays], "payments": len(pays)}
        if it["status"] == "duplicate_payment":
            covered.update(p["id"] for p in pays)
            out.append(_finding("duplicate_payment", "high", abs(Decimal(it["difference_aed"])), [inv["id"]] + [p["id"] for p in pays], ev, facts,
                                "request_refund_or_credit", letter="duplicate_payment_refund", party=it["counterparty"]))
        elif it["status"] == "overpaid":
            covered.update(p["id"] for p in pays)
            out.append(_finding("supplier_overpayment", "medium", abs(Decimal(it["difference_aed"])), [inv["id"]] + [p["id"] for p in pays], ev, facts,
                                "request_refund_or_credit", letter="overcharge_dispute", party=it["counterparty"]))
        elif it["status"] == "short_paid":
            out.append(_finding("supplier_balance_due", "low", it["difference_aed"], [inv["id"]] + [p["id"] for p in pays], ev, facts,
                                "settle_supplier_balance", party=it["counterparty"]))

    prov = recon.get("provider")
    if prov:
        for p in prov["items"]:
            if p["status"] == "missing":
                rec = ix[p["payout"]]
                led = [l for l in records if l["kind"] == "ledger" and p["payout_id"] and p["payout_id"] in (l.get("reference") or "").upper()]
                covered.update(l["id"] for l in led)
                ev = [_ev(rec, "provider_payout")] + [_ev(l, "ledger_entry") for l in led]
                out.append(_finding("missing_payout", "high", p["net"], [rec["id"]] + [l["id"] for l in led], ev,
                                    {"payout_id": p["payout_id"], "net": p["net"], "gross": p["gross"], "fees": p["fees"], "payout_date": rec.get("date"),
                                     "party": "payment provider", "currency": "AED", "recorded_in_ledger": bool(led), "period_end": period_end},
                                    "ask_provider_payout", letter="missing_transaction_enquiry", party=None,
                                    factors=[("recorded_but_not_received", 6)] if led else None))
    card = recon.get("card_sales")
    if card and Decimal(card["difference"]) != 0:
        out.append(_finding("card_sales_difference", "medium", abs(Decimal(card["difference"])), card["invoices"], [_ev(ix[i], "sales_summary") for i in card["invoices"]],
                            card, "reconcile_card_sales"))

    bl = recon.get("bank_vs_ledger")
    if bl:
        for m in bl["mismatched"]:
            b, l = ix[m["bank"]], ix[m["ledger"]]
            out.append(_finding("ledger_amount_error", "high", abs(Decimal(m["difference"])), [b["id"], l["id"]], [_ev(b, "bank_line"), _ev(l, "ledger_entry")],
                                {"reference": max(m["shared"], key=len) if m["shared"] else b.get("reference"), "bank_amount": m["bank_amount"], "ledger_amount": m["ledger_amount"],
                                 "difference": str(abs(Decimal(m["difference"]))), "date": b.get("date"), "currency": "AED",
                                 "transposition": sorted(m["bank_amount"].replace(".", "").lstrip("-")) == sorted(m["ledger_amount"].replace(".", "").lstrip("-"))},
                                "post_correcting_entry", confidence="certain"))
        for m in bl["matched"]:
            if m["date_gap"] > 5:
                b, l = ix[m["bank"]], ix[m["ledger"]]
                out.append(_finding("date_inconsistency", "low", 0, [b["id"], l["id"]], [_ev(b, "bank_line"), _ev(l, "ledger_entry")],
                                    {"reference": b.get("reference"), "bank_date": b.get("date"), "ledger_date": l.get("date"), "days": m["date_gap"],
                                     "amount": m["amount"], "currency": "AED"}, "correct_posting_date", factors=[("cut_off_risk", 4)]))
        for bid in bl["bank_only"]:
            if bid in covered:
                continue
            b = ix[bid]
            charge = any(w in (b.get("description") or "").lower() for w in ("charge", "fee", "commission", "رسوم", "frais"))
            out.append(_finding("bank_charge_unrecorded" if charge else "bank_item_unrecorded", "low" if charge else "medium",
                                abs(Decimal(b["amount"])), [bid], [_ev(b, "bank_line")],
                                {"reference": b.get("reference"), "description": b.get("description"), "date": b.get("date"), "amount": str(abs(Decimal(b["amount"]))),
                                 "direction": "in" if Decimal(b["amount"]) > 0 else "out", "currency": "AED"},
                                "record_bank_charge" if charge else "record_or_investigate_bank_item"))
        for lid in bl["ledger_only"]:
            if lid in covered:
                continue
            l = ix[lid]
            cheque = any(w in ((l.get("description") or "") + (l.get("reference") or "")).lower() for w in ("cheque", "chq", "شيك", "chèque"))
            near_end = bool(period_end and l.get("date") and (date.fromisoformat(period_end) - date.fromisoformat(l["date"])).days <= 7)
            kind = "uncleared_cheque" if (cheque and Decimal(l["amount"]) < 0 and near_end) else "ledger_item_not_in_bank"
            out.append(_finding(kind, "low" if kind == "uncleared_cheque" else "medium", abs(Decimal(l["amount"])), [lid], [_ev(l, "ledger_entry")],
                                {"reference": l.get("reference"), "description": l.get("description"), "date": l.get("date"), "amount": str(abs(Decimal(l["amount"]))),
                                 "currency": "AED"}, "confirm_cheque_presented" if kind == "uncleared_cheque" else "investigate_ledger_item"))

    for bid in recon.get("unsupported_payments", []):
        b = ix[bid]
        amt = abs(Decimal(b["amount"]))
        led = [l for l in records if l["kind"] == "ledger" and l.get("reference") == b.get("reference")]
        factors = []
        if amt % 1000 == 0:
            factors.append(("round_amount", 8))
        if amt >= 20000:
            factors.append(("large_amount", 6))
        if not any(w in (b.get("description") or "").lower() for w in ("llc", "ltd", "l.l.c", "fze", "company", "gmbh")):
            factors.append(("individual_payee", 5))
        out.append(_finding("payment_without_invoice", "high", amt, [bid] + [l["id"] for l in led], [_ev(b, "bank_payment")] + [_ev(l, "ledger_entry") for l in led],
                            {"reference": b.get("reference"), "description": b.get("description"), "date": b.get("date"), "amount": str(amt), "currency": "AED",
                             "ledger_account": led[0].get("account") if led else None},
                            "obtain_support_and_approval", confidence="possible", factors=factors))

    for doc in recon.get("documents", []):
        s = ix[doc["document"]]
        if doc["status"] == "differs":
            r = ix[doc["register"]]
            out.append(_finding("document_register_difference", "medium", 0, [s["id"], r["id"]], [_ev(s, "invoice_document"), _ev(r, "register_line")],
                                {"invoice_no": doc["invoice_no"], "differences": doc["differences"]}, "correct_register"))
        elif doc["status"] == "not_in_register":
            out.append(_finding("invoice_not_in_register", "medium", s.get("gross") or 0, [s["id"]], [_ev(s, "invoice_document")],
                                {"invoice_no": doc["invoice_no"], "party": s.get("counterparty")}, "add_to_register"))

    for ids in recon.get("duplicate_invoice_numbers", []):
        out.append(_finding("duplicate_invoice_number", "medium", ix[ids[0]].get("gross") or 0, ids, [_ev(ix[i], "register_line") for i in ids],
                            {"invoice_no": ix[ids[0]].get("invoice_no"), "count": len(ids)}, "remove_duplicate_invoice"))

    # VAT findings
    for ln in vat.get("lines", []):
        rec = ix[ln["record"]]
        for r in ln.get("reasons", []):
            code = r["code"]
            base = {"invoice_no": ln.get("invoice_no"), "party": ln.get("party"), "net": ln["net_aed"], "vat_due": ln.get("vat_due"),
                    "vat_stated": ln.get("vat_stated"), "currency": "AED", "reference_law": r.get("ref"), "invoice_date": rec.get("date"), **r["params"]}
            ev = [_ev(rec, "invoice")]
            if code == "vat_amount_differs":
                diff = abs(Decimal(r["params"]["difference"]))
                if ln["side"] == "sales":
                    out.append(_finding("vat_undercharged" if Decimal(r["params"]["difference"]) > 0 else "vat_overcharged", "medium", diff, [rec["id"]], ev, base,
                                        "issue_tax_credit_or_debit_note", letter="vat_discrepancy_clarification", party=ln.get("party")))
                else:
                    out.append(_finding("vat_supplier_amount", "low", diff, [rec["id"]], ev, base, "ask_supplier_corrected_invoice",
                                        letter="invoice_discrepancy_notification", party=ln.get("party")))
            elif code == "vat_invoice_no_trn":
                out.append(_finding("vat_invalid_invoice", "medium", ln.get("vat_claimed") or ln.get("vat_due") or 0, [rec["id"]], ev, base,
                                    "request_valid_tax_invoice", letter="vat_discrepancy_clarification", party=ln.get("party")))
            elif code == "vat_invoice_not_titled":
                out.append(_finding("vat_invoice_not_titled", "medium", ln.get("vat_claimed") or 0, [rec["id"]], ev, base, "request_valid_tax_invoice",
                                    letter="vat_discrepancy_clarification", party=ln.get("party")))
            elif code == "vat_reverse_charge_missing":
                out.append(_finding("vat_reverse_charge_missing", "medium", ln["vat_due"], [rec["id"]], ev, base, "account_reverse_charge"))
            elif code == "vat_blocked":
                out.append(_finding("vat_blocked_input", "low", ln.get("vat_claimed") or ln.get("vat_due") or 0, [rec["id"]], ev, base, "exclude_blocked_input_tax"))
            elif code == "vat_export_evidence":
                out.append(_finding("vat_export_evidence", "info", 0, [rec["id"]], ev, base, "keep_export_evidence", confidence="likely"))
            elif code == "vat_charged_on_zero_rated":
                out.append(_finding("vat_charged_on_zero_rated", "medium", r["params"].get("stated") or 0, [rec["id"]], ev, base, "issue_tax_credit_or_debit_note",
                                    letter="vat_discrepancy_clarification", party=ln.get("party")))
            elif code == "vat_emirate_missing":
                out.append(_finding("vat_emirate_missing", "low", 0, [rec["id"]], ev, base, "record_emirate"))
            elif code == "vat_customer_trn_missing":
                out.append(_finding("vat_customer_trn_missing", "low", 0, [rec["id"]], ev, base, "check_customer_registration"))
            elif code == "vat_fx_missing":
                out.append(_finding("fx_rate_missing", "medium", 0, [rec["id"]], ev, base, "provide_fx_rate"))
            elif code == "vat_cash_pending":
                out.append(_finding("vat_cash_payment_watch", "info", 0, [rec["id"]], ev, base, "watch_cash_rule"))

    # Missing data flags from reading the documents.
    for r in records:
        for f in r.get("flags", []):
            if f in ("missing_date", "unreadable_date", "missing_amount", "missing_invoice_no"):
                out.append(_finding("missing_information", "low", 0, [r["id"]], [_ev(r, "record")], {"field": f, "reference": r.get("reference")}, "complete_record"))

    # Deduplicate by id, keep the highest risk first.
    seen, final = set(), []
    for f in sorted(out, key=lambda f: (-f["risk"], f["type"], f["id"])):
        if f["id"] not in seen:
            seen.add(f["id"])
            final.append(f)
    return final


# ---------------------------------------------------------------- risk-based sampling
def sample(records: list[dict], findings: list[dict], size: int = 10) -> dict:
    """Pick bank transactions for detailed testing: the riskiest first, then an even
    spread across the rest by value so that no part of the population is skipped.
    Every pick says why it was chosen; the same data always gives the same sample."""
    bank = [r for r in records if r["kind"] == "bank" and r.get("amount")]
    if not bank:
        return {"population": 0, "items": []}
    flagged = {}
    for f in findings:
        for rid in f["records"]:
            flagged.setdefault(rid, []).append(f["type"])
    amounts = sorted(abs(Decimal(r["amount"])) for r in bank)
    p80 = amounts[int(0.8 * (len(amounts) - 1))]
    scored = []
    for r in bank:
        a = abs(Decimal(r["amount"]))
        why, score = [], 0
        if r["id"] in flagged:
            score += 40; why.append({"code": "linked_to_finding", "types": flagged[r["id"]]})
        if a >= p80:
            score += 20; why.append({"code": "top_20_percent_value"})
        if a >= 1000 and a % 1000 == 0:
            score += 10; why.append({"code": "round_amount"})
        d = date.fromisoformat(r["date"]) if r.get("date") else None
        if d and d.weekday() >= 5:
            score += 8; why.append({"code": "weekend_posting"})
        if d and d.day >= 28:
            score += 6; why.append({"code": "period_end_cut_off"})
        scored.append((score, a, r, why))
    scored.sort(key=lambda s: (-s[0], -s[1], s[2]["id"]))
    risk_n = max(1, (size * 2) // 3)
    picked = [s for s in scored[:risk_n] if s[0] > 0]
    rest = sorted([s for s in scored if s not in picked], key=lambda s: -s[1])
    k = size - len(picked)
    if k > 0 and rest:
        step = max(1, len(rest) // k)
        for s in rest[::step][:k]:
            picked.append((s[0], s[1], s[2], s[3] + [{"code": "systematic_coverage"}]))
    covered_value = sum((s[1] for s in picked), ZERO)
    total_value = sum((abs(Decimal(r["amount"])) for r in bank), ZERO)
    return {"population": len(bank), "population_value": str(q(total_value)), "sample_size": len(picked),
            "coverage": str(q(covered_value / total_value * 100)) if total_value else "0",
            "method": "risk_then_systematic", "items": [{"record": s[2]["id"], "score": s[0], "amount": str(s[1]), "date": s[2].get("date"),
                                                          "reference": s[2].get("reference"), "description": s[2].get("description"), "why": s[3]} for s in picked]}
