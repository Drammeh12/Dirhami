"""Words for findings, in the user's language, built from the finding's own facts."""
from __future__ import annotations

from decimal import Decimal

from .i18n import t
from .letters import fdate, flist
from .money import fmt


def money(v, lang, cur="AED"):
    return fmt(Decimal(str(v)), cur or "AED", lang) if v not in (None, "") else "—"


def params(f: dict, lang: str) -> dict:
    x = f.get("facts", {})
    cur = x.get("currency") or "AED"
    p = {k: v for k, v in x.items() if isinstance(v, (str, int)) and v is not None}
    for k in ("expected", "received", "difference", "invoice_amount", "paid", "net", "gross", "fees", "amount", "bank_amount", "ledger_amount",
              "vat_due", "vat_stated", "stated", "expected_vat"):
        if x.get(k) not in (None, ""):
            p[k] = money(x[k], lang, cur)
    for k in ("invoice_date", "due_date", "payout_date", "date", "bank_date", "ledger_date", "period_end"):
        if x.get(k):
            p[k] = fdate(x[k], lang)
    p["amount_aed"] = money(f.get("amount_aed"), lang, cur)
    p["party"] = x.get("party") or f.get("counterparty") or "—"
    p["payment_refs"] = flist(x.get("payment_refs") or [], lang) or "—"
    p["payment_dates"] = flist(x.get("payment_dates") or [], lang, lambda d: fdate(d, lang)) or "—"
    p["paid_dates"] = flist(x.get("paid_dates") or [], lang, lambda d: fdate(d, lang)) or "—"
    if "category" in x:
        p["category"] = t(lang, "vat.blocked." + str(x["category"]))
    if "field" in x:
        p["field"] = t(lang, "field." + str(x["field"]))
    return p


def finding_text(f: dict, lang: str) -> dict:
    p = params(f, lang)
    base = "f." + f["type"]
    return {
        "title": t(lang, base + ".title", **p),
        "why": t(lang, base + ".why", **p),
        "step": t(lang, "step." + f["next_step"], **p),
        "severity": t(lang, "sev." + f["severity"]),
        "confidence": t(lang, "conf." + f["confidence"]),
        "factors": [t(lang, "risk." + r["code"]) + f" (+{r['points']})" for r in f.get("risk_factors", [])],
        "letter": t(lang, "letter." + f["letter"]) if f.get("letter") else None,
    }


def evidence_text(e: dict, lang: str) -> str:
    where = e.get("where") or {}
    loc = []
    if where.get("page"):
        loc.append(t(lang, "where.page", n=where["page"]))
    if where.get("sheet") and not str(where["sheet"]).endswith((".csv", ".pdf")):
        loc.append(t(lang, "where.sheet", name=where["sheet"]))
    if where.get("row"):
        loc.append(t(lang, "where.row", n=where["row"]))
    return f"{t(lang, 'role.' + e['role'])}: {e.get('doc_name') or ''} {('(' + ', '.join(loc) + ')') if loc else ''}".strip()
