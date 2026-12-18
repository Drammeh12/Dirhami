"""What the language model does inside the agent team, when one is configured.

Three jobs, each small and checked:
  Orchestrator  explains in plain words why it chose these agents for this request.
  Verifier      gives a second opinion on each finding it kept, from the original rows,
                and may say "unsure". It can only add caution: it never removes a finding,
                never raises one, and never changes an amount.
  Report agent  writes a short briefing for the person who will decide.

Every number a model writes is checked against the computed results (agent.verify_numbers);
an answer with a figure that is not in its sources is thrown away, and the step is shown as
done by rules instead. With no model, or when every provider fails, the team runs on rules
alone and the result is the same, without the AI text.

Set DIRHAMI_AI_AGENTS=off to keep the agents on rules only (the chat still uses the model).
"""
from __future__ import annotations

import json
import os
import time

from . import llm

LANG_NAME = {"en": "English", "ar": "Arabic", "fr": "French"}
MAX_REVIEWS = 5  # second opinions per run: enough for the findings a person reads first

RULES = ("You work inside Dirhami, a team of agents that checks the books of businesses in the UAE. "
         "Use only the facts given. Copy every amount, date and reference exactly as given; never calculate, "
         "estimate or round. Never call anything fraud or say money was stolen: call it a matter to check. "
         "A person makes every decision; you advise. Plain, short sentences.")


class Session:
    """AI help for one run. After a call that no provider could answer, the rest of the run stays on rules,
    so a missing quota never makes a check slow."""

    def __init__(self, lang: str = "en"):
        self.lang = lang if lang in LANG_NAME else "en"
        self.on = llm.available() and os.environ.get("DIRHAMI_AI_AGENTS", "on").lower() not in ("off", "0", "no", "false")
        self.calls = 0

    def _ask_json(self, system: str, user: str, sources: list, text_keys: tuple) -> tuple[dict, dict] | None:
        if not self.on:
            return None
        self.calls += 1
        r = llm.complete_json(RULES + "\n" + system, user)
        if not r:
            print("[ai] agent step: no usable answer from any model, so this run continues on rules", flush=True)
            self.on = False  # nobody answered: rules only for the rest of this run
            return None
        obj, used = r
        from .agent import verify_numbers
        for k in text_keys:
            v = obj.get(k)
            if not isinstance(v, str) or not v.strip():
                print(f"[ai] {used['name']} answered without the '{k}' field; answer not used", flush=True)
                return None
            ok, bad = verify_numbers(v, sources)
            if not ok:
                print(f"[ai] {used['name']} wrote figures not in the records ({', '.join(bad[:3])}); answer not used", flush=True)
                return None  # a figure that is not in the sources: the answer is not used
            obj[k] = v.strip()[:900]
        return obj, used


def by(used: dict) -> str:
    return f"{used['name']} · {used['model']}" if used.get("model") else used["name"]


def plan(ai: Session, task: str, kinds: set, team: list[str], missing: list[str]) -> tuple[str, dict] | None:
    r = ai._ask_json(
        "You are the Orchestrator. Explain in one or two sentences, to a finance officer, why these agents were chosen for "
        f"this request and what they will do. Write in {LANG_NAME[ai.lang]}. Return {{\"why\": \"...\"}}.",
        json.dumps({"request": task, "documents": sorted(kinds), "agents_chosen": team, "documents_missing": missing}, ensure_ascii=False),
        [team, sorted(kinds), missing], ("why",))
    return (r[0]["why"], r[1]) if r else None


def _row(rec: dict) -> dict:
    keep = ("date", "amount", "currency", "counterparty", "invoice_no", "reference", "description", "doc_name", "where")
    return {k: rec.get(k) for k in keep if rec.get(k) not in (None, "")}


def review(ai: Session, finding: dict, records: dict) -> tuple[dict, dict] | None:
    rows = [_row(records[e["record"]]) for e in finding.get("evidence", []) if e.get("record") in records][:6]
    facts = {k: v for k, v in (finding.get("facts") or {}).items() if not isinstance(v, (dict, list)) or k in ("invoice_numbers", "paid_dates")}
    src = [rows, facts, finding.get("amount_aed"), finding.get("type")]
    r = ai._ask_json(
        "You are the Verifier, giving a second opinion. Rules found the issue below; look at the original rows and say whether "
        "they support it. Answer \"agree\" if the rows clearly support it, \"unsure\" if there is an innocent explanation a person "
        f"should rule out first (for example a replacement invoice or a regular payment). Give the reason in one or two sentences in "
        f"{LANG_NAME[ai.lang]}, naming what in the rows supports it. Return {{\"opinion\": \"agree\" or \"unsure\", \"reason\": \"...\"}}.",
        json.dumps({"issue_type": finding.get("type"), "verdict_by_rules": finding.get("verdict") or finding.get("confidence"),
                    "amount": finding.get("amount_aed"), "facts": facts, "rows": rows}, ensure_ascii=False, default=str),
        src, ("reason",))
    if not r or r[0].get("opinion") not in ("agree", "unsure"):
        return None
    return {"opinion": r[0]["opinion"], "reason": r[0]["reason"], "by": by(r[1])}, r[1]


def briefing(ai: Session, findings: list[dict], rejected: list[dict], checks: list[dict], texts: dict) -> tuple[str, dict] | None:
    from collections import Counter
    top = [{"title": texts.get(f["id"], f["type"]), "amount": f.get("amount_aed"), "severity": f.get("severity"),
            "second_opinion": (f.get("ai_review") or {}).get("opinion")} for f in findings[:5]]
    why = Counter(x.get("reason") for x in rejected)
    facts = {"findings": len(findings), "top_findings": top, "cleared_by_verifier": len(rejected),
             "cleared_reasons": dict(why), "checks_passed": sum(1 for c in checks if c.get("ok")), "checks": len(checks)}
    r = ai._ask_json(
        "You are the Report agent. Write a briefing of three to five sentences for the finance officer who must decide: what to "
        "look at first and why, what was cleared, and what a person still has to confirm. Do not repeat every number. Write in "
        f"{LANG_NAME[ai.lang]}. Return {{\"text\": \"...\"}}.",
        json.dumps(facts, ensure_ascii=False, default=str), [facts], ("text",))
    return (r[0]["text"], r[1]) if r else None


def step(trace, agent: str, tool: str, t0: float, used: dict, code: str, **params):
    trace.steps.append({"agent": agent, "tool": tool, "status": "done", "ms": int((time.perf_counter() - t0) * 1000),
                        "by": by(used), "summary": {"code": code, "params": params}})
