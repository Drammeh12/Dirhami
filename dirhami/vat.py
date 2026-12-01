"""UAE VAT intelligence: treatment, invoice validity, input-tax recovery, reverse charge
and a draft VAT201, with a working line for every amount.

The applicable rate and the recoverability of input tax are separate questions here:
a standard-rated purchase can still carry VAT that the business may not recover.
Where the records do not say enough, the line is marked for professional review
instead of being guessed.
"""
from __future__ import annotations

import json
import os
from datetime import date
from decimal import Decimal

from .money import ZERO, FxTable, q

RULES_PATH = os.path.join(os.path.dirname(__file__), "rules", "uae_vat.json")
with open(RULES_PATH, encoding="utf-8") as _f:
    RULES = json.load(_f)


def version_for(on: date | None) -> dict:
    vs = sorted(RULES["versions"], key=lambda v: v["effective_from"])
    chosen = vs[0]
    for v in vs:
        if on is None or date.fromisoformat(v["effective_from"]) <= on:
            chosen = v
    return chosen


def _has(text: str, words) -> str | None:
    t = (text or "").lower()
    for w in words:
        if w.lower() in t:
            return w
    return None


def _dec(v) -> Decimal | None:
    return Decimal(v) if v not in (None, "") else None


def _emirate(rec) -> str | None:
    blob = " ".join(str(rec.get(k) or "") for k in ("emirate", "description", "counterparty"))
    for em, words in RULES["emirate_words"].items():
        if _has(blob, words):
            return em
    return None


def _reason(code, ref=None, **params):
    r = {"code": code, "params": {k: (str(v) if isinstance(v, Decimal) else v) for k, v in params.items()}}
    if ref:
        r["ref"] = RULES["references"].get(ref, ref)
    return r


def _rate_of(rec, net, vat) -> Decimal | None:
    raw = str(rec.get("vat_rate") or "").strip().replace("%", "")
    if raw:
        try:
            v = Decimal(raw)
            return v / 100 if v > 1 else v
        except Exception:  # noqa: BLE001
            pass
    if net and vat is not None and net != 0:
        return q(vat / net * 100) / 100
    return None


def assess_line(rec: dict, side: str, fx: FxTable, org: dict, single_doc: dict | None) -> dict:
    d = date.fromisoformat(rec["date"]) if rec.get("date") else None
    v = version_for(d)
    std = Decimal(v["standard_rate"])
    cur = rec.get("currency") or "AED"
    net, vat_stated, gross = _dec(rec.get("net")), _dec(rec.get("vat")), _dec(rec.get("gross"))
    if net is None and gross is not None:
        net = gross - (vat_stated or ZERO)
    conv = fx.convert(net or ZERO, cur, d)
    net_aed = conv.amount_aed
    vat_stated_aed = fx.convert(vat_stated, cur, d).amount_aed if vat_stated is not None else None
    text = " ".join(str(rec.get(k) or "") for k in ("category", "treatment", "description", "counterparty", "emirate"))
    reasons, status = [], "ok"
    line = {"record": rec["id"], "side": side, "invoice_no": rec.get("invoice_no"), "party": rec.get("counterparty"),
            "date": rec.get("date"), "currency": cur, "net": str(net) if net is not None else None,
            "net_aed": str(net_aed), "conversion": conv.as_dict(), "vat_stated": str(vat_stated) if vat_stated is not None else None,
            "rules_version": v["id"], "where": rec.get("where"), "doc_id": rec.get("doc_id")}

    def worse(new):
        order = ["ok", "info", "needs_evidence", "review", "error"]
        return new if order.index(new) > order.index(status) else status

    if net is None:
        line.update({"treatment": None, "vat_due": None, "recoverable": None, "status": "review",
                     "reasons": [_reason("vat_no_amount")], "method": "No taxable amount could be read from the record."})
        return line
    if cur != "AED" and conv.source == "missing":
        reasons.append(_reason("vat_fx_missing", "foreign_currency", currency=cur))
        status = worse("review")

    rate_stated = _rate_of(rec, net, vat_stated)
    foreign = bool(_has(text, RULES["foreign_words"])) or (cur != "AED" and not rec.get("trn"))

    if side == "sales":
        emirate = _emirate(rec)
        if _has(text, RULES["exempt_words"]):
            treat = "EX"
        elif _has(text, RULES["zero_rated_words"]) or (foreign and rate_stated == 0):
            treat = "ZR"
        else:
            treat = "SR"
        if treat == "SR":
            vat_due = q(net_aed * std)
            line["method"] = f"{net_aed} AED x {std * 100:.0f}% = {vat_due} AED"
            if vat_stated_aed is not None and abs(vat_stated_aed - vat_due) > Decimal("0.01"):
                reasons.append(_reason("vat_amount_differs", "rate", stated=vat_stated_aed, expected=vat_due,
                                       difference=q(vat_due - vat_stated_aed)))
                status = worse("error")
            if not emirate:
                reasons.append(_reason("vat_emirate_missing", "return"))
                status = worse("review")
            if rec.get("customer_trn") is None and not rec.get("trn") and gross is not None and \
                    fx.convert(gross, cur, d).amount_aed >= Decimal(v["simplified_invoice_limit"]) and "various" not in text.lower():
                reasons.append(_reason("vat_customer_trn_missing", "tax_invoice", limit=v["simplified_invoice_limit"]))
                status = worse("review")
            line["box"] = RULES["emirates"].get(emirate or "", "1?")
            line["emirate"] = emirate
        elif treat == "ZR":
            vat_due = ZERO
            line["method"] = "Zero-rated export: 0% on " + f"{net_aed} AED"
            if vat_stated_aed:
                reasons.append(_reason("vat_charged_on_zero_rated", "zero_rated", stated=vat_stated_aed))
                status = worse("error")
            reasons.append(_reason("vat_export_evidence", "zero_rated"))
            status = worse("needs_evidence")
            line["box"] = "4"
        else:
            vat_due = ZERO
            line["method"] = "Exempt supply: no VAT charged"
            line["box"] = "5"
        line.update({"treatment": treat, "vat_due": str(vat_due), "recoverable": None})

    else:  # purchases
        imported = bool(_has(text, RULES["import_words"])) or (foreign and not rec.get("trn") and not vat_stated)
        blocked = None
        for b in RULES["blocked"]:
            if _has(text, b["words"]) and not _has(text, b["unless"]):
                blocked = b
                break
        if _has(text, RULES["out_of_scope_words"]):
            line.update({"treatment": "OOS", "vat_due": "0.00", "recoverable": "0.00", "method": "Outside the scope of VAT", "status": "ok", "reasons": []})
            return line
        if imported:
            treat = "RC"
            vat_due = q(net_aed * std)
            line["method"] = f"Reverse charge: {net_aed} AED x {std * 100:.0f}% = {vat_due} AED, declared as output (box 3) and recovered as input (box 10)"
            booked = "reverse" in str(rec.get("treatment", "")).lower() or "عكسي" in str(rec.get("treatment", ""))
            if not booked:
                reasons.append(_reason("vat_reverse_charge_missing", "reverse_charge", amount=vat_due))
                status = worse("error")
            recoverable = ZERO if blocked else vat_due
            if blocked:
                reasons.append(_reason("vat_blocked", blocked["reference"], category=blocked["id"]))
            line.update({"treatment": "RC", "vat_due": str(vat_due), "recoverable": str(recoverable), "box": "3/10"})
        else:
            treat = "SR" if (rate_stated is None or rate_stated > 0) else "ZR"
            vat_due = q(net_aed * std) if treat == "SR" else ZERO
            claim = vat_stated_aed if vat_stated_aed is not None else vat_due
            line["method"] = f"{net_aed} AED x {std * 100:.0f}% = {vat_due} AED charged by the supplier"
            recoverable = claim
            if treat == "SR" and vat_stated_aed is not None and abs(vat_stated_aed - vat_due) > Decimal("0.01"):
                reasons.append(_reason("vat_amount_differs", "rate", stated=vat_stated_aed, expected=vat_due,
                                       difference=q(vat_due - vat_stated_aed)))
                status = worse("review")
            # Is there a valid tax invoice behind the claim?
            supplier_trn = rec.get("trn") or (single_doc or {}).get("supplier_trn")
            if treat == "SR" and not supplier_trn:
                reasons.append(_reason("vat_invoice_no_trn", "tax_invoice"))
                recoverable = ZERO
                status = worse("error")
            if single_doc is not None and not single_doc.get("titled") and treat == "SR":
                reasons.append(_reason("vat_invoice_not_titled", "tax_invoice"))
                recoverable = ZERO
                status = worse("error")
            if blocked:
                reasons.append(_reason("vat_blocked", blocked["reference"], category=blocked["id"], amount=claim))
                recoverable = ZERO
                status = worse("review")
            line.update({"treatment": treat, "vat_due": str(vat_due), "vat_claimed": str(claim), "recoverable": str(q(recoverable)), "box": "9"})
        if "cash" in text.lower() and v["pending"]:
            reasons.append(_reason("vat_cash_pending", v["pending"][0]["reference"]))
            status = worse("info")
    if cur != "AED" and conv.source != "missing":
        reasons.append(_reason("vat_fx_used", "foreign_currency", rate=conv.rate, source=conv.source))
    line["reasons"] = reasons
    line["status"] = status
    return line


def assess(records: list[dict], org: dict) -> dict:
    fx = FxTable()
    for r in records:
        if r["kind"] == "fx" and r.get("rate") and r.get("date"):
            fx.add(r["currency"], date.fromisoformat(r["date"]), Decimal(r["rate"]), "rate table")
    singles = {str(r.get("invoice_no") or "").upper(): r for r in records if r.get("single")}
    lines = []
    reg_nos = set()
    for r in records:
        if r["kind"] in ("sales_invoices", "purchase_invoices") and not r.get("single"):
            reg_nos.add(str(r.get("invoice_no") or "").upper())
            lines.append(assess_line(r, "sales" if r["kind"] == "sales_invoices" else "purchases", fx, org,
                                     singles.get(str(r.get("invoice_no") or "").upper())))
    for no, s in singles.items():
        if no not in reg_nos:
            lines.append(assess_line(s, "sales" if s["kind"] == "sales_invoices" else "purchases", fx, org, s))
    return {"lines": lines, "return": vat201(lines), "rules": [v["id"] for v in RULES["versions"]],
            "pending": [p for v in RULES["versions"] for p in v["pending"]]}


def vat201(lines: list[dict]) -> dict:
    boxes = {k: {"amount": ZERO, "vat": ZERO} for k in ("1a", "1b", "1c", "1d", "1e", "1f", "1g", "2", "3", "4", "5", "6", "7", "9", "10")}
    review = []
    for ln in lines:
        if ln.get("treatment") is None:
            review.append(ln["record"])
            continue
        net = Decimal(ln["net_aed"])
        t = ln["treatment"]
        if ln["side"] == "sales":
            if t == "SR":
                box = ln.get("box")
                if box in boxes:
                    boxes[box]["amount"] += net
                    boxes[box]["vat"] += Decimal(ln["vat_due"])
                else:
                    review.append(ln["record"])
            elif t == "ZR":
                boxes["4"]["amount"] += net
            elif t == "EX":
                boxes["5"]["amount"] += net
        else:
            if t == "RC":
                boxes["3"]["amount"] += net
                boxes["3"]["vat"] += Decimal(ln["vat_due"])
                boxes["10"]["amount"] += net
                boxes["10"]["vat"] += Decimal(ln["recoverable"])
            elif t == "SR" and Decimal(ln["recoverable"]) > 0:
                boxes["9"]["amount"] += net
                boxes["9"]["vat"] += Decimal(ln["recoverable"])
    out = {k: {"amount": str(q(v["amount"])), "vat": str(q(v["vat"]))} for k, v in boxes.items()}
    sales_boxes = ("1a", "1b", "1c", "1d", "1e", "1f", "1g", "2", "3", "4", "5", "6", "7")
    out["8"] = {"amount": str(q(sum((boxes[k]["amount"] for k in sales_boxes), ZERO))),
                "vat": str(q(sum((boxes[k]["vat"] for k in sales_boxes), ZERO)))}
    out["11"] = {"amount": str(q(boxes["9"]["amount"] + boxes["10"]["amount"])), "vat": str(q(boxes["9"]["vat"] + boxes["10"]["vat"]))}
    due, rec = Decimal(out["8"]["vat"]), Decimal(out["11"]["vat"])
    out["12"] = {"vat": str(q(due))}
    out["13"] = {"vat": str(q(rec))}
    out["14"] = {"vat": str(q(due - rec))}
    out["needs_review"] = review
    out["draft"] = True
    return out
