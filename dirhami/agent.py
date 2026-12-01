"""The Dirhami agent: understands a request, chooses tools, runs them, checks the
results and explains them with the records behind them.

Tools are deterministic code. The agent decides which to run and in what order, and
every step is recorded in a trace the user can see. When a language model is
configured it may phrase answers, but any figure in its answer that does not appear
in a tool result is caught and the answer is withheld.
"""
from __future__ import annotations

import re
import time
from datetime import date
from decimal import Decimal, InvalidOperation

from . import analysis, findings as F, llm, recon, vat
from .i18n import t
from .letters import FOR_FINDING, draft as draft_letter
from .money import ZERO, q
from .present import evidence_text, finding_text, money

TOOLS = [
    {"name": "read_documents", "label": "tool.read_documents"},
    {"name": "normalise_records", "label": "tool.normalise_records"},
    {"name": "reconcile", "label": "tool.reconcile"},
    {"name": "check_vat", "label": "tool.check_vat"},
    {"name": "validate_totals", "label": "tool.validate_totals"},
    {"name": "detect_findings", "label": "tool.detect_findings"},
    {"name": "risk_sample", "label": "tool.risk_sample"},
    {"name": "analyse_finances", "label": "tool.analyse_finances"},
]


class Trace:
    def __init__(self):
        self.steps = []

    def step(self, tool, fn, summary=None):
        t0 = time.perf_counter()
        try:
            out = fn()
            st = "done"
        except Exception as e:  # noqa: BLE001 - a failed tool is shown, not hidden
            out, st = None, "failed"
            summary = lambda _o, e=e: {"code": "trace.failed", "params": {"error": type(e).__name__}}  # noqa: E731
        ms = int((time.perf_counter() - t0) * 1000)
        s = summary(out) if summary else None
        self.steps.append({"tool": tool, "status": st, "ms": ms, "summary": s})
        return out


# ---------------------------------------------------------------- independent checks
def validate(records, R, V, A) -> list[dict]:
    """Re-check the computed figures a second way before anything is shown."""
    checks = []
    ix = {r["id"]: r for r in records}
    bc = A.get("balance_check")
    if bc is not None:
        checks.append({"code": "check.statement_balance", "ok": bc["ok"], "detail": len(bc["breaks"])})
    bl = R.get("bank_vs_ledger")
    if bl:
        nb = sum(1 for r in records if r["kind"] == "bank")
        nl = sum(1 for r in records if r["kind"] == "ledger")
        ok = (len(bl["matched"]) + len(bl["mismatched"]) + len(bl["bank_only"]) == nb and
              len(bl["matched"]) + len(bl["mismatched"]) + len(bl["ledger_only"]) == nl)
        checks.append({"code": "check.every_line_accounted", "ok": ok, "detail": f"{nb}/{nl}"})
    if R:
        ok = all(Decimal(i["expected_aed"]) - Decimal(i["received_aed"]) == Decimal(i["difference_aed"])
                 for i in R.get("receivables", []) + R.get("payables", []) if not i.get("card_summary"))
        checks.append({"code": "check.invoice_differences", "ok": ok})
    if not V:
        return checks
    ok = True
    for ln in V.get("lines", []):
        if ln.get("treatment") in ("SR", "RC"):
            std = Decimal("0.05")
            if q(Decimal(ln["net_aed"]) * std) != Decimal(ln["vat_due"]):
                ok = False
    checks.append({"code": "check.vat_lines", "ok": ok})
    r = V.get("return", {})
    if r:
        due = sum((Decimal(r[k]["vat"]) for k in ("1a", "1b", "1c", "1d", "1e", "1f", "1g", "2", "3", "6", "7")), ZERO)
        ok = due == Decimal(r["12"]["vat"]) and Decimal(r["12"]["vat"]) - Decimal(r["13"]["vat"]) == Decimal(r["14"]["vat"])
        checks.append({"code": "check.vat_return", "ok": ok})
    return checks


def _check_findings(fs, records) -> dict:
    ids = {r["id"] for r in records}
    ok = all(f["evidence"] and all(e["record"] in ids for e in f["evidence"]) for f in fs)
    return {"code": "check.findings_have_evidence", "ok": ok, "detail": len(fs)}


# ---------------------------------------------------------------- the full analysis
TASKS = {  # what each button asks the agent to do; later tasks reuse what earlier ones found
    "reconcile": ("reconcile",),
    "vat": ("vat",),
    "audit": ("reconcile", "vat", "findings", "sample"),
    "analyse": ("reconcile", "vat", "analysis"),
    "all": ("reconcile", "vat", "analysis", "findings", "sample"),
}
SECTIONS = ("reconcile", "vat", "analysis", "findings", "sample")


def fingerprint(docs) -> str:
    return ",".join(sorted(d["id"] for d in docs))


def bank_facts(records) -> dict:
    """Closing balance and a daily balance line straight from the bank statement, for the dashboard."""
    bank = sorted((r for r in records if r["kind"] == "bank" and r.get("date")), key=lambda r: (r["date"], r.get("row") or 0))
    by_day = {}
    for r in bank:
        if r.get("balance") not in (None, ""):
            by_day[r["date"]] = str(q(Decimal(r["balance"])))
    series = [{"date": d, "balance": b} for d, b in sorted(by_day.items())]
    return {"bank_lines": len(bank), "bank_closing": series[-1]["balance"] if series else None, "balance_series": series}


def analyse_engagement(ctx: dict, task: str = "all", prev: dict | None = None) -> dict:
    """Run what the person asked for: reconcile, check VAT, audit, analyse, or everything. The agent plans,
    runs only the tools that task needs, validates what it computed, and proposes next steps."""
    parts = TASKS.get(task) or TASKS["all"]
    records, docs, org = ctx["records"], ctx["documents"], ctx.get("org", {})
    period_end = date.fromisoformat(ctx["period_end"]) if ctx.get("period_end") else None
    fp = fingerprint(docs)
    base = dict(prev) if prev and prev.get("fingerprint") == fp else {}
    if base and "done" not in base:  # runs saved before tasks existed did everything
        base["done"] = list(SECTIONS)
    tr = Trace()
    kinds = {k for x in docs for k in x.get("kinds", [])}
    tr.step("plan_work", lambda: plan_work(kinds), lambda P: {"code": "trace.plan_work_missing" if P["missing"] else "trace.plan_work",
            "params": {"n": len(P["possible"]), "missing": P["missing"]}})
    tr.step("read_documents", lambda: docs, lambda d: {"code": "trace.read_documents",
            "params": {"n": len(d), "kinds": sorted({k for x in d for k in x.get("kinds", [])})}})
    tr.step("normalise_records", lambda: records, lambda r: {"code": "trace.normalise_records",
            "params": {"n": len(r), "currencies": sorted({x.get("currency") or "AED" for x in r}), "flags": sum(len(x.get("flags", [])) for x in r)}})
    out = {}
    if "reconcile" in parts:
        out["recon"] = tr.step("reconcile", lambda: recon.reconcile(records, period_end), lambda R: {"code": "trace.reconcile", "params": {
            "matched": len(R["bank_vs_ledger"]["matched"]) if R.get("bank_vs_ledger") else 0,
            "unmatched": (len(R["bank_vs_ledger"]["bank_only"]) + len(R["bank_vs_ledger"]["ledger_only"])) if R.get("bank_vs_ledger") else 0,
            "invoices": len(R["receivables"]) + len(R["payables"])}}) or {}
    if "vat" in parts:
        out["vat"] = tr.step("check_vat", lambda: vat.assess(records, org), lambda V: {"code": "trace.check_vat", "params": {
            "lines": len(V["lines"]), "issues": sum(1 for x in V["lines"] if x["status"] not in ("ok", "info")),
            "payable": V["return"]["14"]["vat"]}}) or {"lines": [], "return": {}}
    R = out.get("recon", base.get("recon")) or {}
    V = out.get("vat", base.get("vat")) or {}
    if "analysis" in parts:
        out["analysis"] = tr.step("analyse_finances", lambda: analysis.analyse(records, R, V), lambda A: {"code": "trace.analyse_finances",
                                  "params": {"days": A.get("basis", {}).get("days", 0)}}) or {}
    if "findings" in parts:
        out["findings"] = tr.step("detect_findings", lambda: F.build(records, R, V, org), lambda fs: {"code": "trace.detect_findings",
                                  "params": {"n": len(fs), "high": sum(1 for f in fs if f["severity"] == "high")}}) or []
    A = out.get("analysis", base.get("analysis")) or {}
    fs = out.get("findings", base.get("findings")) or []

    def _validate():
        c = validate(records, out.get("recon") or {}, out.get("vat") or {}, out.get("analysis") or {})
        if "findings" in out:
            c.append(_check_findings(fs, records))
        return c
    new_checks = tr.step("validate_totals", _validate, lambda c: {"code": "trace.validate_totals",
                         "params": {"passed": sum(1 for x in c if x["ok"]), "total": len(c)}}) or []
    if "sample" in parts:
        out["sample"] = tr.step("risk_sample", lambda: F.sample(records, fs, 8), lambda S: {"code": "trace.risk_sample",
                                "params": {"n": S.get("sample_size", 0), "population": S.get("population", 0), "coverage": S.get("coverage", "0")}}) or {}
    checks = {c["code"]: c for c in base.get("checks", [])}
    checks.update({c["code"]: c for c in new_checks})
    checks = list(checks.values())
    done = sorted(set(base.get("done", [])) | set(parts), key=SECTIONS.index)
    actions = tr.step("decide_next", lambda: decide_next(kinds, V, fs, checks, done), lambda a: {"code": "trace.decide_next",
                      "params": {"n": len(a), "letters": sum(1 for x in a if x["type"] == "draft_letter")}}) or []
    run = {**base, **out, "at": time.time(), "task": task, "fingerprint": fp, "done": done, "trace": tr.steps, "checks": checks, "actions": actions}
    for k, empty in (("recon", {}), ("vat", {"lines": [], "return": {}}), ("analysis", {}), ("findings", []), ("sample", {})):
        run.setdefault(k, empty)
    run["summary"] = summarise(run, docs, records)
    return run


MONEY_TYPES = {"underpayment", "overdue_receivable", "duplicate_payment", "supplier_overpayment", "missing_payout", "customer_overpayment"}


def summarise(run, docs, records) -> dict:
    fs, V, R, done = run["findings"], run["vat"], run["recon"], run["done"]
    audited = "findings" in done
    bl = R.get("bank_vs_ledger") or {}
    s = {"findings": len(fs) if audited else None, "high": sum(1 for f in fs if f["severity"] == "high"),
         "medium": sum(1 for f in fs if f["severity"] == "medium"), "low": sum(1 for f in fs if f["severity"] in ("low", "info")),
         "recoverable": str(q(sum((Decimal(f["amount_aed"]) for f in fs if f["type"] in MONEY_TYPES), ZERO))) if audited else None,
         "at_stake": str(q(sum((Decimal(f["amount_aed"]) for f in fs if f["severity"] in ("high", "medium")), ZERO))) if audited else None,
         "vat_payable": V.get("return", {}).get("14", {}).get("vat") if "vat" in done else None,
         "letters_suggested": sum(1 for f in fs if f.get("letter")),
         "checks_passed": all(c["ok"] for c in run["checks"]), "checks": len(run["checks"]),
         "documents": len(docs), "records": len(records), "model": llm.available(), "done": done,
         "bank_matched": len(bl.get("matched", [])) if bl else None,
         "exceptions": (len(bl.get("mismatched", [])) + len(bl.get("bank_only", [])) + len(bl.get("ledger_only", []))) if bl else None}
    s.update(bank_facts(records))
    return s


# ---------------------------------------------------------------- planning and next actions
# Which checks the documents make possible. The agent looks at what it was given before it works,
# and says what is missing instead of pretending to check something it cannot.
CHECKS_NEED = {
    "bank_vs_ledger": ({"bank"}, {"ledger"}),
    "receivables": ({"sales_invoices", "tax_invoice"}, {"bank", "ledger"}),
    "payables": ({"purchase_invoices", "tax_invoice"}, {"bank", "ledger"}),
    "provider_payouts": ({"provider"}, {"bank"}),
    "vat": ({"sales_invoices", "purchase_invoices", "tax_invoice", "ledger"}, None),
}
CORE_KINDS = ("bank", "ledger", "sales_invoices", "purchase_invoices")


def plan_work(kinds: set) -> dict:
    possible = [c for c, (a, b) in CHECKS_NEED.items() if kinds & a and (b is None or kinds & b)]
    missing = [k for k in CORE_KINDS if k not in kinds]
    return {"possible": possible, "missing": missing}


def decide_next(kinds: set, V: dict, fs: list, checks: list, done=SECTIONS) -> list:
    """The agent's own proposals after it has looked at the results. Nothing here is carried out
    without a person: letters are drafted only when someone presses the button, and never sent."""
    acts = []
    failed = [c for c in checks if not c["ok"]]
    if failed:
        acts.append({"type": "fix_checks", "priority": 0, "n": len(failed)})
    for k in CORE_KINDS:
        if k not in kinds:
            acts.append({"type": "request_document", "priority": 1 if k in ("bank", "ledger") else 3, "kind": k})
    high = [f for f in fs if f["severity"] == "high"]
    if high:
        acts.append({"type": "review_high", "priority": 1, "n": len(high)})
    for f in sorted((f for f in fs if f.get("letter")), key=lambda f: -f["risk"])[:3]:
        acts.append({"type": "draft_letter", "priority": 2, "finding": f["id"], "letter": f["letter"],
                     "party": f.get("counterparty") or "", "amount": f["amount_aed"]})
    nv = sum(1 for x in V.get("lines", []) if x["status"] not in ("ok", "info"))
    if nv:
        acts.append({"type": "review_vat", "priority": 2, "n": nv})
    # Work not done yet: the agent proposes it, the person decides.
    for task, need in (("reconcile", "reconcile"), ("vat", "vat"), ("audit", "findings"), ("analyse", "analysis")):
        if need not in done:
            acts.append({"type": "run_task", "priority": 2, "task": task})
    return sorted(acts, key=lambda a: a["priority"])


# ---------------------------------------------------------------- answering questions
INTENTS = [
    ("letter", r"\bletter|\bdraft|\bclaim\b|\bwrite\b|خطاب|رسالة|مطالبة|اكتب|lettre|rédige|réclamation"),
    ("reconcile", r"reconcil|discrepanc|unmatched|mismatch|\bmatch|bank (vs|and|against) (the )?ledger|differences?\b|مطابق|الفروق|فروق|تسوية|غير متطابق|rapproch|écart|non rapproch"),
    ("explain", r"\bwhy\b|\bexplain|\bhow did|\bshow me|لماذا|اشرح|وضح|كيف|pourquoi|expliqu|montre"),
    ("vat", r"\bvat\b|\btax\b|vat201|ضريبة|القيمة المضافة|\btva\b|impôt"),
    ("receivables", r"unpaid|owe|overdue|outstanding|receivable|debtor|غير مدفوع|متأخر|مستحق|المدينين|impayé|en retard|créance"),
    ("duplicates", r"duplicate|twice|double|مكرر|مرتين|doublon|deux fois"),
    ("cash", r"\bcash\b|forecast|liquidity|runway|سيولة|توقع|نقد|trésorerie|prévision"),
    ("sample", r"\bsample|sampling|test which|عينة|échantillon"),
    ("top", r"biggest|largest|most important|worst|priority|first|أكبر|أهم|plus important|prioritaire"),
    ("summary", r"summar|overview|what did you find|findings|result|ملخص|النتائج|ماذا وجدت|résumé|synthèse|résultats"),
]
REF = re.compile(r"\b([A-Z]{1,6}-?[A-Z0-9]*-?\d{2,}(?:-\d+)*)\b", re.I)


def _intent(qtext: str) -> str:
    for name, pat in INTENTS:
        if re.search(pat, qtext, re.I):
            return name
    return "summary" if len(qtext.strip()) < 4 else "unknown"


def _match_finding(qtext: str, fs: list[dict], records_ix: dict) -> dict | None:
    refs = {m.upper() for m in REF.findall(qtext)}
    if refs:
        for f in fs:
            facts = f["facts"]
            pool = {str(facts.get(k) or "").upper() for k in ("invoice_no", "payout_id", "reference")}
            pool |= {str(records_ix[r].get("reference") or "").upper() for r in f["records"] if r in records_ix}
            pool |= {str(records_ix[r].get("invoice_no") or "").upper() for r in f["records"] if r in records_ix}
            if refs & pool:
                return f
    low = qtext.lower()
    for f in fs:
        party = (f.get("counterparty") or f["facts"].get("party") or "").lower()
        words = [w for w in re.findall(r"[a-z؀-ۿ]{4,}", party) if w not in ("trading", "group", "services")]
        if words and any(w in low for w in words):
            return f
    m = re.search(r"#\s*(\d+)|finding\s+(\d+)|الملاحظة\s+(\d+)|constat\s+(\d+)", low)
    if m:
        n = int(next(g for g in m.groups() if g))
        if 1 <= n <= len(fs):
            return fs[n - 1]
    return None


def _evidence_line(f, lang):
    return "; ".join(evidence_text(e, lang) for e in f["evidence"][:4])


def answer(ctx: dict, run: dict | None, question: str, lang: str, history: list | None = None) -> dict:
    tr = Trace()
    if not run:
        return {"text": t(lang, "agent.no_run"), "trace": [], "cites": [], "actions": []}
    fs = run["findings"]
    ix = {r["id"]: r for r in ctx["records"]}
    intent = _intent(question)
    if intent == "explain" and re.search(dict(INTENTS)["vat"], question, re.I) and not REF.search(question):
        intent = "vat"  # "explain the VAT position" is a VAT question, not one finding
    done = run.get("done", SECTIONS)
    need = {"reconcile": ("reconcile", "reconcile"), "vat": ("vat", "vat"), "cash": ("analysis", "analyse")}.get(intent, ("findings", "audit"))
    if need[0] not in done and not (intent in ("summary", "unknown") and "reconcile" in done):
        tr.steps.append({"tool": "understand_request", "status": "done", "ms": 0,
                         "summary": {"code": "trace.intent", "params": {"intent": t(lang, "intent." + intent), "target": None}}})
        return {"text": t(lang, "agent.need_task", task=t(lang, "task." + need[1])), "trace": tr.steps, "cites": [],
                "actions": [{"type": "run_task", "task": need[1]}]}
    target = _match_finding(question, fs, ix)
    tr.steps.append({"tool": "understand_request", "status": "done", "ms": 0,
                     "summary": {"code": "trace.intent", "params": {"intent": t(lang, "intent." + intent), "target": (target or {}).get("id")}}})
    det = _deterministic(ctx, run, intent, target, lang, tr)
    if llm.available() and intent in ("unknown", "explain", "summary", "top", "reconcile"):
        try:
            text, used = _with_model(ctx, run, question, lang, history or [], tr)
            ok, bad = verify_numbers(text, used + [det["text"]])
            if ok and text:
                det["text"] = text
                det["by"] = "model"
            else:
                det["note"] = t(lang, "agent.withheld")
                tr.steps.append({"tool": "verify_numbers", "status": "blocked", "ms": 0, "summary": {"code": "trace.withheld", "params": {"figures": ", ".join(bad[:3])}}})
        except Exception as e:  # noqa: BLE001
            tr.steps.append({"tool": "language_model", "status": "failed", "ms": 0, "summary": {"code": "trace.failed", "params": {"error": type(e).__name__}}})
    det["trace"] = tr.steps
    return det


def _deterministic(ctx, run, intent, target, lang, tr) -> dict:
    fs, S, A, V = run["findings"], run["summary"], run["analysis"], run["vat"]
    cites, actions = [], []
    if intent == "letter":
        f = target or next((x for x in fs if x.get("letter")), None)
        tr.steps.append({"tool": "select_finding", "status": "done", "ms": 0, "summary": {"code": "trace.selected", "params": {"id": (f or {}).get("id")}}})
        if not f:
            return {"text": t(lang, "agent.not_found", what=t(lang, "agent.a_letter_finding")), "cites": [], "actions": []}
        ft = finding_text(f, lang)
        if not (f.get("letter") or FOR_FINDING.get(f["type"])):
            return {"text": t(lang, "agent.no_letter", title=ft["title"], step=ft["step"]), "cites": [{"finding": f["id"], "records": f["records"]}], "actions": [{"type": "open_finding", "id": f["id"]}]}
        L = tr.step("draft_letter", lambda: draft_letter(f, lang, ctx.get("org", {}), ctx.get("ref", "DH"), ctx.get("signatory")),
                    lambda L: {"code": "trace.letter", "params": {"type": t(lang, "letter." + (L.get("type") or "x"))}})
        if not L or L.get("error"):
            return {"text": t(lang, "agent.letter_blocked", missing=", ".join((L or {}).get("missing", []))), "cites": [], "actions": []}
        return {"text": t(lang, "agent.letter_ready", letter=t(lang, "letter." + L["type"]), party=ft and (f.get("counterparty") or t(lang, "agent.the_provider")),
                            amount=money(f["amount_aed"], lang)), "cites": [{"finding": f["id"], "records": f["records"]}],
                "actions": [{"type": "draft_letter", "finding": f["id"], "lang": lang}], "letter": L}
    if intent in ("explain", "top") or (intent == "unknown" and target):
        f = target or (fs[0] if fs else None)
        if not f:
            return {"text": t(lang, "agent.none_found"), "cites": [], "actions": []}
        ft = finding_text(f, lang)
        tr.steps.append({"tool": "get_evidence", "status": "done", "ms": 0, "summary": {"code": "trace.evidence", "params": {"n": len(f["evidence"])}}})
        key = "agent.top" if intent == "top" and not target else "agent.finding"
        acts = [{"type": "open_finding", "id": f["id"]}]
        if f.get("letter"):
            acts.append({"type": "draft_letter", "finding": f["id"], "lang": lang})
        return {"text": t(lang, key, title=ft["title"], why=ft["why"], step=ft["step"], evidence=_evidence_line(f, lang),
                          risk=f["risk"], factors=", ".join(ft["factors"][2:]) or "—"),
                "cites": [{"finding": f["id"], "records": f["records"]}], "actions": acts}
    if intent == "reconcile" or (intent in ("summary", "unknown") and "findings" not in run.get("done", SECTIONS)):
        return _recon_answer(ctx, run, lang, tr)
    if intent == "vat":
        r = V.get("return", {})
        issues = [x for x in fs if x["type"].startswith("vat_") and x["severity"] != "info"]
        tr.steps.append({"tool": "check_vat", "status": "done", "ms": 0, "summary": {"code": "trace.vat_lookup", "params": {"n": len(issues)}}})
        lst = "; ".join(finding_text(x, lang)["title"] for x in issues[:5]) or "—"
        return {"text": t(lang, "agent.vat", due=money(r["12"]["vat"], lang), rec=money(r["13"]["vat"], lang), payable=money(r["14"]["vat"], lang),
                          n=len(issues), list=lst), "cites": [{"finding": x["id"], "records": x["records"]} for x in issues], "actions": [{"type": "open_tab", "tab": "vat"}]}
    if intent == "receivables":
        items = [x for x in fs if x["type"] in ("underpayment", "overdue_receivable", "open_receivable")]
        total = sum((Decimal(x["amount_aed"]) for x in items), ZERO)
        lst = "; ".join(f"{x['facts'].get('invoice_no')} ({x['facts'].get('party')}): {money(x['amount_aed'], lang)}" for x in items)
        return {"text": t(lang, "agent.receivables", n=len(items), total=money(total, lang), list=lst or "—"),
                "cites": [{"finding": x["id"], "records": x["records"]} for x in items], "actions": [{"type": "open_tab", "tab": "findings"}]}
    if intent == "duplicates":
        items = [x for x in fs if x["type"] in ("duplicate_payment", "duplicate_invoice_number")]
        if not items:
            return {"text": t(lang, "agent.no_duplicates"), "cites": [], "actions": []}
        ft = finding_text(items[0], lang)
        return {"text": t(lang, "agent.finding", title=ft["title"], why=ft["why"], step=ft["step"], evidence=_evidence_line(items[0], lang),
                          risk=items[0]["risk"], factors="—"), "cites": [{"finding": x["id"], "records": x["records"]} for x in items],
                "actions": [{"type": "open_finding", "id": items[0]["id"]}]}
    if intent == "cash":
        fc, c = A.get("forecast"), A.get("cash", {})
        if not fc:
            return {"text": t(lang, "agent.no_cash"), "cites": [], "actions": []}
        return {"text": t(lang, "agent.cash", opening=money(c.get("opening"), lang), closing=money(c.get("closing"), lang), net=money(c.get("net"), lang),
                          forecast=money(fc["ending_cash"], lang), collections=money(fc["collections"], lang), recurring=money(fc["recurring_outflows"], lang),
                          vat=money(fc["vat_payable"], lang), days=A["basis"]["days"]), "cites": [], "actions": [{"type": "open_tab", "tab": "analysis"}]}
    if intent == "sample":
        sm = run.get("sample", {})
        lst = "; ".join(f"{i['reference']} ({money(i['amount'], lang)})" for i in sm.get("items", [])[:8])
        return {"text": t(lang, "agent.sample", n=sm.get("sample_size", 0), population=sm.get("population", 0), coverage=sm.get("coverage", "0"), list=lst),
                "cites": [], "actions": [{"type": "open_tab", "tab": "sample"}]}
    if intent == "summary" or intent == "unknown":
        top = fs[0] if fs else None
        text = t(lang, "agent.summary", docs=S["documents"], records=S["records"], client=ctx.get("client_name", ""), n=S["findings"], high=S["high"],
                 medium=S["medium"], low=S["low"], top=finding_text(top, lang)["title"] if top else "—", at_stake=money(S["at_stake"], lang),
                 recoverable=money(S["recoverable"], lang), vat=money(S["vat_payable"] or "0", lang), letters=S["letters_suggested"])
        if intent == "unknown":
            text = t(lang, "agent.help") + "\n\n" + text
        return {"text": text, "cites": [{"finding": f["id"], "records": f["records"]} for f in fs[:3]], "actions": [{"type": "open_tab", "tab": "findings"}]}
    return {"text": t(lang, "agent.help"), "cites": [], "actions": []}


def _recon_answer(ctx, run, lang, tr) -> dict:
    """What the reconciliation found, item by item, with the records behind each line."""
    R = run["recon"]
    ix = {r["id"]: r for r in ctx["records"]}
    bl = R.get("bank_vs_ledger") or {}
    items, cites = [], []
    ref = lambda r: r.get("reference") or r.get("description") or "—"
    for m in bl.get("mismatched", []):
        b, l = ix.get(m["bank"], {}), ix.get(m["ledger"], {})
        both = ref(b) if ref(b) == ref(l) else f"{ref(b)} / {ref(l)}"
        items.append(t(lang, "agent.recon_amount", ref=both, bank=money(b.get("amount"), lang), ledger=money(l.get("amount"), lang)))
        cites.append({"records": [m["bank"], m["ledger"]]})
    for i in bl.get("bank_only", []):
        r = ix.get(i, {})
        items.append(t(lang, "agent.recon_bank_only", ref=ref(r), amount=money(r.get("amount"), lang), date=r.get("date") or ""))
        cites.append({"records": [i]})
    for i in bl.get("ledger_only", []):
        r = ix.get(i, {})
        items.append(t(lang, "agent.recon_ledger_only", ref=ref(r), amount=money(r.get("amount"), lang), date=r.get("date") or ""))
        cites.append({"records": [i]})
    for m in bl.get("matched", []):
        if m.get("date_gap", 0) > 5:
            b = ix.get(m["bank"], {})
            items.append(t(lang, "agent.recon_date_gap", ref=ref(b), days=m["date_gap"]))
    for inv in R.get("receivables", []) + R.get("payables", []):
        if inv.get("card_summary") or inv["status"] in ("paid", "paid_fx_difference"):
            continue
        items.append(t(lang, "agent.recon_invoice", inv=inv.get("invoice_no") or "—", party=inv.get("counterparty") or "—",
                       status=t(lang, "inv." + inv["status"]), diff=money(inv.get("difference_aed"), lang)))
    for p in (R.get("provider") or {}).get("items", []):
        if p.get("status") != "received":
            items.append(t(lang, "agent.recon_payout", id=p.get("payout_id") or "—", net=money(p.get("net"), lang)))
    tr.steps.append({"tool": "reconciliation_summary", "status": "done", "ms": 0, "summary": {"code": "trace.recon_lookup", "params": {"n": len(items)}}})
    head = t(lang, "agent.recon", client=ctx.get("client_name") or "", matched=len(bl.get("matched", [])),
             bank=len(bl.get("matched", [])) + len(bl.get("mismatched", [])) + len(bl.get("bank_only", [])),
             net_bank=money(bl.get("bank_net_movement"), lang), net_ledger=money(bl.get("ledger_net_movement"), lang)) if bl else t(lang, "agent.recon_no_bank")
    body = "\n".join("• " + x for x in items) if items else t(lang, "agent.recon_clean")
    return {"text": head + "\n" + body, "cites": cites[:10], "actions": [{"type": "open_tab", "tab": "reconciliation"}]}


# ---------------------------------------------------------------- the model, kept honest
NUMBER = re.compile(r"(?<![\w.])(\d{1,3}(?:[, \s]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?)(?![\w])")


REF_TOKEN = re.compile(r"\b[A-Za-z]{1,8}(?:-[A-Za-z0-9]+)+\b|\b1\d{14}\b")


def _numbers(text: str) -> set[Decimal]:
    out = set()
    text = REF_TOKEN.sub(" ", text or "")  # references such as INV-2026-0142 or a TRN are not amounts
    for m in NUMBER.findall(text):
        s = m.replace(" ", "").replace(" ", "")
        if re.search(r",\d{1,2}$", s) and "." not in s:
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
        try:
            out.add(Decimal(s).normalize())
        except InvalidOperation:
            pass
    return out


def verify_numbers(text: str, sources: list) -> tuple[bool, list[str]]:
    """Every figure the model writes must exist in what the tools returned. Small whole
    numbers (counts, days, dates up to 31, years) are allowed."""
    import json as _j
    allowed = set()
    for s in sources:
        allowed |= _numbers(s if isinstance(s, str) else _j.dumps(s, ensure_ascii=False))
    bad = []
    for n in _numbers(text):
        if n == n.to_integral_value() and (abs(n) <= 31 or 2000 <= n <= 2100 or n in (5, 100)):
            continue
        if n not in allowed:
            bad.append(format(n, "f"))
    return (not bad), bad


MODEL_TOOLS = [
    {"name": "list_findings", "description": "List this engagement's findings with id, type, severity, risk, amount in AED and title.", "schema": {"type": "object", "properties": {}}},
    {"name": "get_finding", "description": "One finding with its facts, evidence records and suggested next step.", "schema": {"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"]}},
    {"name": "get_records", "description": "Source records (bank lines, ledger entries, invoices) by id.", "schema": {"type": "object", "properties": {"ids": {"type": "array", "items": {"type": "string"}}}, "required": ["ids"]}},
    {"name": "vat_summary", "description": "Draft VAT201 boxes and VAT issues.", "schema": {"type": "object", "properties": {}}},
    {"name": "reconciliation_summary", "description": "Bank-to-ledger matching, unmatched lines, amount differences, invoice payment status and card payouts.", "schema": {"type": "object", "properties": {}}},
    {"name": "cash_summary", "description": "Cash movement, receivables ageing and the 30-day forecast with its assumptions.", "schema": {"type": "object", "properties": {}}},
]


def _with_model(ctx, run, question, lang, history, tr):
    fs = run["findings"]
    ix = {r["id"]: r for r in ctx["records"]}

    def call(name, args):
        t0 = time.perf_counter()
        if name == "list_findings":
            out = [{"id": f["id"], "type": f["type"], "severity": f["severity"], "risk": f["risk"], "amount_aed": f["amount_aed"],
                    "title": finding_text(f, lang)["title"]} for f in fs]
        elif name == "get_finding":
            f = next((x for x in fs if x["id"] == args.get("id")), None)
            out = {"finding": f, "text": finding_text(f, lang)} if f else {"error": "not_found"}
        elif name == "get_records":
            out = [{k: v for k, v in ix[i].items() if k != "raw"} for i in (args.get("ids") or [])[:20] if i in ix]
        elif name == "vat_summary":
            out = {"return": run["vat"]["return"], "issues": [finding_text(f, lang)["title"] for f in fs if f["type"].startswith("vat_")]}
        elif name == "reconciliation_summary":
            out = {"text": _recon_answer(ctx, run, lang, Trace())["text"], "bank_vs_ledger": {k: v for k, v in (run["recon"].get("bank_vs_ledger") or {}).items() if k != "matched"}}
        elif name == "cash_summary":
            a = run["analysis"]
            out = {k: a.get(k) for k in ("cash", "receivables_ageing", "forecast", "indicators", "basis")}
        else:
            out = {"error": "unknown_tool"}
        tr.steps.append({"tool": name, "status": "done", "ms": int((time.perf_counter() - t0) * 1000), "summary": {"code": "trace.model_tool", "params": {"tool": name}}})
        return out

    system = (
        "You are Dirhami, an audit and financial operations agent for businesses in the UAE. Answer in the user's language "
        f"({ {'en': 'English', 'ar': 'Arabic', 'fr': 'French'}[lang] }). Use the tools to look up facts. Every amount, date and reference "
        "you mention must be copied exactly from a tool result; never calculate, estimate or round a figure yourself. If the tools do not "
        "contain the answer, say so. Do not call anything fraud; call it a matter for investigation. Keep answers short and plain, and name "
        "the records that support each statement. You assist professionals; you do not replace their judgement."
    )
    msgs = [{"role": m["role"], "content": m["text"]} for m in history[-6:] if m.get("role") in ("user", "assistant")]
    msgs.append({"role": "user", "content": question})
    text, used = llm.chat(system, msgs, MODEL_TOOLS, call)
    tr.steps.append({"tool": "language_model", "status": "done", "ms": 0, "summary": {"code": "trace.model_answer", "params": {}}})
    return text, used
