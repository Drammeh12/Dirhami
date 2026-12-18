"""Dirhami's agent team.

One request (reconcile, check VAT, audit, analyse, or everything) is handled by a small
team of specialised agents that share one case file:

  Orchestrator         reads the request and the documents, decides which agents are needed and
                       in what order, passes work between them and combines the result.
  Document agent       reads and normalises the uploaded files and says what is missing.
  Reconciliation agent matches bank, ledger, invoices, payments and card payouts.
  VAT agent            applies UAE VAT and drafts the VAT201.
  Analysis agent       cash flow, receivables, forecast.
  Discrepancy agent    investigates what does not add up: unmatched items, payments made twice,
                       wrong amounts; answers the Verifier's questions.
  Verifier agent       independent: re-reads the original rows for every finding and every total,
                       and confirms, downgrades or rejects. It can send work back.
  Report agent         risk-based audit sample, the summary and the proposed next steps.

Every figure is computed by deterministic code (the tools); the agents decide what to run,
check each other's work and explain it. Each hand-off is written to the case file and shown
to the user as the trace, so a reviewer can follow exactly who did what and why.
"""
from __future__ import annotations

import time
from collections import Counter
from datetime import date

from . import ai as AI, analysis, findings as F, payments as P, recon, vat


SHOWN_QUESTIONS = 3  # questions between agents shown one by one in the trace; the rest are counted


class Case:
    """The shared case file every agent reads from and writes to."""

    def __init__(self, ctx: dict, task: str, prev: dict | None, trace):
        from .agent import SECTIONS, TASKS, fingerprint
        self.records, self.docs, self.org = ctx["records"], ctx["documents"], ctx.get("org", {})
        self.period_end = date.fromisoformat(ctx["period_end"]) if ctx.get("period_end") else None
        self.task = task if task in TASKS else "all"
        self.parts = TASKS[self.task]
        self.fp = fingerprint(self.docs)
        base = dict(prev) if prev and prev.get("fingerprint") == self.fp else {}
        if base and "done" not in base:
            base["done"] = list(SECTIONS)
        self.base, self.out, self.trace = base, {}, trace
        self.kinds = {k for x in self.docs for k in x.get("kinds", [])}
        self.rejected: list[dict] = []  # what the Verifier threw out, and why, kept for transparency
        self.lang = ctx.get("lang") or "en"
        self.ai = AI.Session(self.lang)  # the language model's part, when one is configured
        # "Later": the rules answer first, so the person is not kept waiting on a model; add_ai() fills in the rest.
        self.ai_later = bool(ctx.get("ai_later")) and self.ai.on
        if self.ai_later:
            self.ai.on = False

    def get(self, key, empty):
        return self.out.get(key, self.base.get(key)) or empty

    def handoff(self, frm: str, to: str, what: str, **params):
        self.trace.steps.append({"agent": frm, "tool": "handoff", "status": "done", "ms": 0,
                                 "summary": {"code": "trace.handoff." + what, "params": {"to": to, **params}}})


class Agent:
    name = "agent"

    def step(self, case: Case, tool: str, fn, summary):
        return case.trace.step(tool, fn, summary, agent=self.name)


class DocumentAgent(Agent):
    name = "documents"

    def run(self, case: Case):
        from .agent import plan_work
        self.step(case, "read_documents", lambda: case.docs, lambda d: {"code": "trace.read_documents",
                  "params": {"n": len(d), "kinds": sorted({k for x in d for k in x.get("kinds", [])})}})
        self.step(case, "normalise_records", lambda: case.records, lambda r: {"code": "trace.normalise_records",
                  "params": {"n": len(r), "currencies": sorted({x.get("currency") or "AED" for x in r}), "flags": sum(len(x.get("flags", [])) for x in r)}})
        return plan_work(case.kinds)


class ReconciliationAgent(Agent):
    name = "reconciliation"

    def run(self, case: Case):
        case.out["recon"] = self.step(case, "reconcile", lambda: recon.reconcile(case.records, case.period_end), lambda R: {"code": "trace.reconcile", "params": {
            "matched": len(R["bank_vs_ledger"]["matched"]) if R.get("bank_vs_ledger") else 0,
            "unmatched": (len(R["bank_vs_ledger"]["bank_only"]) + len(R["bank_vs_ledger"]["ledger_only"])) if R.get("bank_vs_ledger") else 0,
            "invoices": len(R["receivables"]) + len(R["payables"])}}) or {}


class VatAgent(Agent):
    name = "vat"

    def run(self, case: Case):
        case.out["vat"] = self.step(case, "check_vat", lambda: vat.assess(case.records, case.org), lambda V: {"code": "trace.check_vat", "params": {
            "lines": len(V["lines"]), "issues": sum(1 for x in V["lines"] if x["status"] not in ("ok", "info")),
            "payable": V["return"]["14"]["vat"]}}) or {"lines": [], "return": {}}


class AnalysisAgent(Agent):
    name = "analysis"

    def run(self, case: Case):
        R, V = case.get("recon", {}), case.get("vat", {})
        case.out["analysis"] = self.step(case, "analyse_finances", lambda: analysis.analyse(case.records, R, V),
                                         lambda A: {"code": "trace.analyse_finances", "params": {"days": A.get("basis", {}).get("days", 0)}}) or {}


class DiscrepancyAgent(Agent):
    name = "discrepancy"

    def run(self, case: Case):
        R, V = case.get("recon", {}), case.get("vat", {})
        found = self.step(case, "detect_findings", lambda: F.build(case.records, R, V, case.org), lambda fs: {"code": "trace.detect_findings",
                          "params": {"n": len(fs), "high": sum(1 for f in fs if f["severity"] == "high")}}) or []
        cands = []
        if P.payments(case.records):
            case.register = reg = P.Register(case.records)
            cands = self.step(case, "check_payments", lambda: P.candidates(case.records, reg), lambda c: {"code": "trace.check_payments", "params": {
                "n": len(c), "rows": len(P.payments(case.records)), "same_invoice": sum(1 for x in c if x["rule"] == "same_invoice")}}) or []
        return found, cands

    def answer(self, case: Case, cand: dict, question: str, quiet: bool = False):
        """The Verifier asked something about a candidate; look at the whole register and answer.
        After the first few, answers are counted in one summary line rather than one line each."""
        if question == "is_it_recurring" and quiet:
            cand["recurrence"] = P.recurrence(case.records, cand, getattr(case, "register", None))
        elif question == "is_it_recurring":
            cand["recurrence"] = self.step(case, "check_recurrence", lambda: P.recurrence(case.records, cand, getattr(case, "register", None)), lambda r: {
                "code": "trace.check_recurrence", "params": {"party": cand.get("supplier") or "", "n": r["occurrences"], "regular": "yes" if r["regular"] else "no"}})
        return cand


class VerifierAgent(Agent):
    name = "verifier"

    def check_findings(self, case: Case, fs: list[dict]) -> list[dict]:
        """Every finding must rest on records that exist, with the amounts they say."""
        ix = {r["id"]: r for r in case.records}
        kept = []
        for f in fs:
            if f["evidence"] and all(e["record"] in ix for e in f["evidence"]):
                kept.append(f)
            else:
                case.rejected.append({"finding": f["id"], "type": f["type"], "reason": "evidence_missing"})
        return kept

    def check_candidates(self, case: Case, cands: list[dict], discrepancy: DiscrepancyAgent) -> list[dict]:
        """Confirm, downgrade or reject each proposed duplicate; ask the Discrepancy agent when unsure."""
        out, reg, asked = [], getattr(case, "register", None), 0
        for c in cands:
            v = P.verify(case.records, c, reg)
            if v["verdict"] == "ask":
                asked += 1
                quiet = asked > SHOWN_QUESTIONS
                if not quiet:
                    case.handoff("verifier", "discrepancy", "question", party=c.get("supplier") or "", amount=c["amounts"][0])
                c = discrepancy.answer(case, c, v["question"], quiet=quiet)
                v = P.verify(case.records, c, reg)
            if v["verdict"] == "rejected":
                case.rejected.append({"records": c["records"], "type": "duplicate_candidate", "reason": v["reason"], "party": c.get("supplier"),
                                      "amount": c["amounts"][-1], "invoice_numbers": c.get("invoice_numbers"), "dates": c.get("dates")})
                continue
            out.append(P.to_finding(case.records, c, v, F._finding, F._ev))
        if asked > SHOWN_QUESTIONS:
            case.handoff("verifier", "discrepancy", "more_questions", n=asked - SHOWN_QUESTIONS)
        return out

    def second_opinions(self, case: Case, fs: list[dict]):
        """With a language model: a second opinion on the findings a person will read first. It can only add caution."""
        if not case.ai.on or not fs:
            return
        t0 = time.perf_counter()
        ix = {r["id"]: r for r in case.records}
        done, unsure, used = 0, 0, None
        for f in sorted(fs, key=lambda x: -x.get("risk", 0))[:AI.MAX_REVIEWS]:
            r = AI.review(case.ai, f, ix)
            if not r:
                continue
            f["ai_review"], used = r
            done += 1
            unsure += r[0]["opinion"] == "unsure"
        if used:
            AI.step(case.trace, "verifier", "ai_review", t0, used, "trace.ai_review", n=done, unsure=unsure)

    def run(self, case: Case, fs: list[dict], cands: list[dict], discrepancy: DiscrepancyAgent):
        from .agent import _check_findings, validate
        n_before = len(fs) + len(cands)
        fs = self.step(case, "verify_findings", lambda: self.check_findings(case, fs) + self.check_candidates(case, cands, discrepancy),
                       lambda kept: {"code": "trace.verify_findings", "params": {"kept": len(kept), "rejected": n_before - len(kept)}}) or []
        if case.rejected:
            why = Counter(x["reason"] for x in case.rejected)
            case.handoff("verifier", "report", "rejected", n=len(case.rejected),
                         reasons=[{"reason": k, "n": v} for k, v in why.most_common()])

        self.second_opinions(case, fs)

        def _totals():
            c = validate(case.records, case.out.get("recon") or {}, case.out.get("vat") or {}, case.out.get("analysis") or {})
            if "findings" in case.parts:
                c.append(_check_findings(fs, case.records))
            return c
        checks = self.step(case, "validate_totals", _totals, lambda c: {"code": "trace.validate_totals",
                           "params": {"passed": sum(1 for x in c if x["ok"]), "total": len(c)}}) or []
        return fs, checks


class ReportAgent(Agent):
    name = "report"

    def run(self, case: Case, fs: list[dict], checks: list[dict]):
        from .agent import SECTIONS, decide_next
        if "sample" in case.parts:
            case.out["sample"] = self.step(case, "risk_sample", lambda: F.sample(case.records, fs, 8), lambda S: {"code": "trace.risk_sample",
                                           "params": {"n": S.get("sample_size", 0), "population": S.get("population", 0), "coverage": S.get("coverage", "0")}}) or {}
        done = sorted(set(case.base.get("done", [])) | set(case.parts), key=SECTIONS.index)
        V = case.get("vat", {})
        actions = self.step(case, "decide_next", lambda: decide_next(case.kinds, V, fs, checks, done), lambda a: {"code": "trace.decide_next",
                            "params": {"n": len(a), "letters": sum(1 for x in a if x["type"] == "draft_letter")}}) or []
        case.briefing = None
        if case.ai.on and (fs or case.rejected):
            from .agent import finding_text
            t0 = time.perf_counter()
            texts = {f["id"]: finding_text(f, case.lang)["title"] for f in fs[:5]}
            r = AI.briefing(case.ai, fs, case.rejected, checks, texts)
            if r:
                case.briefing = {"text": r[0], "by": AI.by(r[1])}
                AI.step(case.trace, "report", "ai_briefing", t0, r[1], "trace.ai_briefing")
        return done, actions


class Orchestrator(Agent):
    """Reads the request and the documents, plans which agents to involve, and runs the team."""
    name = "orchestrator"

    def __init__(self):
        self.documents, self.recon, self.vat = DocumentAgent(), ReconciliationAgent(), VatAgent()
        self.analysis, self.discrepancy, self.verifier, self.report = AnalysisAgent(), DiscrepancyAgent(), VerifierAgent(), ReportAgent()

    def plan(self, case: Case) -> list[str]:
        team = ["documents"]
        # An agent joins only when the request needs it and the documents give it something to work on:
        # a payments register alone has nothing to reconcile and no VAT lines.
        if "reconcile" in case.parts and case.kinds & {"bank", "ledger", "sales_invoices", "purchase_invoices", "provider"}:
            team.append("reconciliation")
        if "vat" in case.parts and case.kinds & {"sales_invoices", "purchase_invoices", "ledger", "tax_invoice"}:
            team.append("vat")
        if "analysis" in case.parts:
            team.append("analysis")
        if "findings" in case.parts:
            team.append("discrepancy")
        team += ["verifier", "report"]
        return team

    def run(self, case: Case) -> dict:
        from .agent import plan_work, summarise
        team = self.plan(case)
        self.step(case, "plan_work", lambda: plan_work(case.kinds), lambda P_: {"code": "trace.plan_work_missing" if P_["missing"] else "trace.plan_work",
                  "params": {"n": len(P_["possible"]), "missing": P_["missing"], "team": len(team)}})
        case.handoff("orchestrator", "team", "plan", agents=", ".join(team))
        if case.ai.on:
            t0 = time.perf_counter()
            r = AI.plan(case.ai, case.task, case.kinds, team, plan_work(case.kinds)["missing"])
            if r:
                AI.step(case.trace, "orchestrator", "ai_plan", t0, r[1], "trace.ai_plan", text=r[0])
        self.documents.run(case)
        if "reconciliation" in team:
            self.recon.run(case)
        if "vat" in team:
            self.vat.run(case)
        if "analysis" in team:
            self.analysis.run(case)
        fs, cands = [], []
        if "discrepancy" in team:
            fs, cands = self.discrepancy.run(case)
            case.handoff("discrepancy", "verifier", "review", n=len(fs) + len(cands))
        verified, checks = self.verifier.run(case, fs, cands, self.discrepancy)
        if "discrepancy" in team:
            case.out["findings"] = sorted(verified, key=lambda f: (-f["risk"], f["type"], f["id"]))
        fs_all = case.get("findings", [])
        old = {c["code"]: c for c in case.base.get("checks", [])}
        old.update({c["code"]: c for c in checks})
        checks = list(old.values())
        done, actions = self.report.run(case, fs_all, checks)
        run = {**case.base, **case.out, "at": time.time(), "task": case.task, "fingerprint": case.fp, "done": done,
               "trace": case.trace.steps, "checks": checks, "actions": actions, "team": team,
               "rejected": case.rejected if "discrepancy" in team else case.base.get("rejected", []),
               "briefing": getattr(case, "briefing", None) or (case.base.get("briefing") if "discrepancy" not in team else None),
               "ai": {"used": case.ai.calls > 0, "on": case.ai.on or case.ai.calls > 0 or case.ai_later, "pending": case.ai_later}}
        for k, empty in (("recon", {}), ("vat", {"lines": [], "return": {}}), ("analysis", {}), ("findings", []), ("sample", {})):
            run.setdefault(k, empty)
        run["summary"] = summarise(run, case.docs, case.records)
        n_pay = sum(1 for r in case.records if r.get("to_pay"))
        run["summary"].update({"to_pay": n_pay, "paid_before": len(case.records) - n_pay, "cleared": len(run.get("rejected") or [])})
        return run


def run_case(ctx: dict, task: str = "all", prev: dict | None = None) -> dict:
    from .agent import Trace
    case = Case(ctx, task, prev, Trace())
    return Orchestrator().run(case)


class _Steps:
    def __init__(self):
        self.steps = []


def add_ai(run: dict, ctx: dict) -> bool:
    """The AI agents' part of a run that the rules already answered: the Orchestrator's plan, the
    Verifier's second opinions and the Report agent's briefing. Each AI step goes into the trace next
    to the agent it belongs to. Returns True when any model answered."""
    from .agent import finding_text, plan_work
    lang = ctx.get("lang") or "en"
    ai = AI.Session(lang)
    if not ai.on:
        run["ai"] = {"used": False, "on": False, "pending": False}
        return False
    trace = run.get("trace") or []
    kinds = {k for x in ctx["documents"] for k in x.get("kinds", [])}

    def put_after(tool: str, steps: list, last=False):
        if not steps:
            return
        at = len(trace)
        if not last:
            idx = [i for i, st in enumerate(trace) if st.get("tool") == tool]
            at = idx[-1] + 1 if idx else len(trace)
        trace[at:at] = steps

    t = _Steps()
    t0 = time.perf_counter()
    r = AI.plan(ai, run.get("task", "all"), kinds, run.get("team") or [], plan_work(kinds)["missing"])
    if r:
        AI.step(t, "orchestrator", "ai_plan", t0, r[1], "trace.ai_plan", text=r[0])
    put_after("plan_work", t.steps)
    fs = run.get("findings") or []
    t = _Steps()
    if ai.on and fs:
        t0 = time.perf_counter()
        ix = {x["id"]: x for x in ctx["records"]}
        done, unsure, used = 0, 0, None
        for f in sorted(fs, key=lambda x: -x.get("risk", 0))[:AI.MAX_REVIEWS]:
            rr = AI.review(ai, f, ix)
            if not rr:
                continue
            f["ai_review"], used = rr
            done += 1
            unsure += rr[0]["opinion"] == "unsure"
        if used:
            AI.step(t, "verifier", "ai_review", t0, used, "trace.ai_review", n=done, unsure=unsure)
    put_after("verify_findings", t.steps)
    t = _Steps()
    if ai.on and (fs or run.get("rejected")):
        t0 = time.perf_counter()
        texts = {f["id"]: finding_text(f, lang)["title"] for f in fs[:5]}
        rb = AI.briefing(ai, fs, run.get("rejected") or [], run.get("checks") or [], texts)
        if rb:
            run["briefing"] = {"text": rb[0], "by": AI.by(rb[1])}
            AI.step(t, "report", "ai_briefing", t0, rb[1], "trace.ai_briefing")
    put_after("", t.steps, last=True)
    run["trace"] = trace
    run["ai"] = {"used": ai.calls > 0 and (bool(run.get("briefing")) or any(f.get("ai_review") for f in fs)), "on": True, "pending": False}
    return ai.calls > 0
