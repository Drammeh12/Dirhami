"""End-to-end test over real HTTP: account, sample company, analysis, agent questions,
letters, exports, isolation between organisations and maker-checker.
Run: python3 -m unittest tests.test_e2e -v"""
from __future__ import annotations

import http.cookiejar
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from decimal import Decimal

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


class Client:
    def __init__(self, base):
        self.base = base
        self.op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def call(self, method, path, body=None, raw=None, headers=None, csrf=True):
        h = {"X-Dirhami": "1"} if csrf else {}
        h.update(headers or {})
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        if body is not None:
            h["Content-Type"] = "application/json"
        req = urllib.request.Request(self.base + path, data=data, method=method, headers=h)
        try:
            with self.op.open(req) as r:
                ct = r.headers.get("Content-Type", "")
                b = r.read()
                return r.status, (json.loads(b) if "json" in ct else b), r.headers
        except urllib.error.HTTPError as e:
            b = e.read()
            return e.code, (json.loads(b) if b.startswith(b"{") else b), e.headers


class E2E(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        os.environ["DIRHAMI_DATA_DIR"] = cls.tmp
        for k in ("ANTHROPIC_API_KEY", "DIRHAMI_LLM_BASE_URL"):
            os.environ.pop(k, None)
        from http.server import ThreadingHTTPServer
        from dirhami import server, store
        store.init(cls.tmp)
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), server.H)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_full_flow(self):
        a = Client(self.base)
        s, r, _ = a.call("POST", "/api/register", {"email": "auditor@firm.example", "password": "Strong-pass-2026", "name": "Layla Haddad",
                                                    "org": "Haddad Audit", "lang": "en"})
        self.assertEqual(s, 200, r)
        s, me, _ = a.call("GET", "/api/me")
        self.assertEqual(me["role"], "admin")
        # The security header is required on every change.
        s, r, _ = a.call("POST", "/api/demo", {}, csrf=False)
        self.assertEqual((s, r["error"]), (403, "csrf"))
        s, eng, _ = a.call("POST", "/api/demo", {})
        self.assertEqual(s, 200, eng)
        eid = eng["id"]
        s, e, _ = a.call("GET", f"/api/engagements/{eid}")
        self.assertEqual(len(e["documents"]), 8)
        kinds = sorted(k for d in e["documents"] for k in d["kinds"])
        self.assertIn("bank", kinds)
        self.assertIn("ledger", kinds)
        # Run the agent.
        s, run, _ = a.call("POST", f"/api/engagements/{eid}/run", {})
        self.assertEqual(s, 200, run)
        self.assertTrue(run["summary"]["checks_passed"], run["checks"])
        types = {f["type"]: f for f in run["findings"]}
        for t in ("underpayment", "duplicate_payment", "missing_payout", "ledger_amount_error", "payment_without_invoice",
                  "overdue_receivable", "vat_reverse_charge_missing", "vat_invalid_invoice", "vat_undercharged", "vat_blocked_input"):
            self.assertIn(t, types)
        self.assertEqual(types["underpayment"]["amount_aed"], "8000.00")
        self.assertEqual(types["duplicate_payment"]["amount_aed"], "4200.00")
        self.assertEqual(types["missing_payout"]["amount_aed"], "14205.30")
        self.assertEqual(run["vat"]["return"]["14"]["vat"], "5014.70")
        for f in run["findings"]:
            self.assertTrue(f["evidence"], f["type"])
        # The agent plans before it works and proposes next steps after.
        tools = [x["tool"] for x in run["trace"]]
        self.assertEqual((tools[0], tools[-1]), ("plan_work", "decide_next"))
        acts = {x["type"] for x in run["actions"]}
        self.assertIn("draft_letter", acts)
        self.assertIn("review_high", acts)
        self.assertNotIn("request_document", acts)  # the sample has every core document
        # Ask the agent in three languages.
        for lang, q in (("en", "Why is INV-2026-0142 flagged?"), ("ar", "لماذا أُشير إلى الفاتورة INV-2026-0142؟"), ("en", "Explain the VAT position")):
            s, ans, _ = a.call("POST", f"/api/engagements/{eid}/ask", {"question": q, "lang": lang})
            self.assertEqual(s, 200, ans)
            self.assertTrue(ans["trace"])
        s, ans, _ = a.call("POST", f"/api/engagements/{eid}/ask", {"question": "Why is INV-2026-0142 flagged?", "lang": "en"})
        self.assertIn("8,000.00", ans["text"])
        self.assertEqual(ans["cites"][0]["finding"], types["underpayment"]["id"])
        # A letter from the agent, then edits, approval and exports.
        s, ans, _ = a.call("POST", f"/api/engagements/{eid}/ask", {"question": "Draft a letter to Marina Bay Contracting", "lang": "ar"})
        self.assertEqual(s, 200, ans)
        lid = ans["letter_id"]
        s, L, _ = a.call("GET", f"/api/engagements/{eid}/letters/{lid}")
        self.assertEqual(L["dir"], "rtl")
        self.assertIn("٨٬٠٠٠٫٠٠", " ".join(L["paragraphs"]))  # Arabic digits in Arabic letters
        self.assertIn("INV-2026-0142", " ".join(L["paragraphs"]))  # codes stay as written
        s, r, _ = a.call("POST", f"/api/engagements/{eid}/letters/{lid}/approve", {})
        self.assertEqual((s, r["error"]), (400, "letter_has_gaps"))
        L["recipient"][1] = "Dubai Investments Park 2, Dubai"
        L["signature"][0] = "Layla Haddad, Engagement Partner"
        s, L2, _ = a.call("PUT", f"/api/engagements/{eid}/letters/{lid}", {"recipient": L["recipient"], "signature": L["signature"]})
        self.assertEqual(s, 200, L2)
        s, L3, _ = a.call("POST", f"/api/engagements/{eid}/letters/{lid}/approve", {})
        self.assertEqual((s, L3["status"]), (200, "approved"), L3)
        s, docx, h = a.call("GET", f"/api/engagements/{eid}/letters/{lid}/docx")
        self.assertEqual(s, 200)
        self.assertTrue(docx.startswith(b"PK"))
        s, x, h = a.call("GET", f"/api/engagements/{eid}/workpapers.xlsx?lang=ar")
        self.assertEqual(s, 200)
        self.assertTrue(x.startswith(b"PK"))
        s, rep, h = a.call("GET", f"/api/engagements/{eid}/report.html?lang=ar")
        self.assertEqual(s, 200)
        self.assertIn('lang="ar" dir="rtl"'.encode(), rep)
        # Findings keep their status across re-runs.
        fid = types["underpayment"]["id"]
        a.call("PUT", f"/api/engagements/{eid}/findings/{fid}", {"status": "investigating", "note": "Called the customer's finance team."})
        s, run2, _ = a.call("POST", f"/api/engagements/{eid}/run", {})
        f2 = next(f for f in run2["findings"] if f["id"] == fid)
        self.assertEqual(f2["status"], "investigating")
        self.assertEqual(f2["notes"][0]["text"], "Called the customer's finance team.")
        # Audit trail is intact.
        s, log, _ = a.call("GET", "/api/audit")
        self.assertTrue(log["verify"]["ok"])
        self.assertGreater(log["verify"]["checked"], 10)

        # Another organisation cannot see any of it.
        b = Client(self.base)
        b.call("POST", "/api/register", {"email": "other@corp.example", "password": "Second-Firm-2026", "name": "Omar", "org": "Other Co"})
        for path in (f"/api/engagements/{eid}", f"/api/engagements/{eid}/run", f"/api/engagements/{eid}/letters/{lid}", f"/api/engagements/{eid}/records"):
            s, r, _ = b.call("GET", path)
            self.assertEqual(s, 404, path)
        s, r, _ = b.call("GET", "/api/engagements")
        self.assertEqual(r, [])

        # Maker-checker: a reviewer approves; the drafter alone cannot once others exist.
        s, r, _ = a.call("POST", "/api/members", {"email": "reviewer@firm.example", "name": "Karim", "role": "reviewer", "password": "Checker-Pass-2026"})
        self.assertEqual(s, 200, r)
        s, ans, _ = a.call("POST", f"/api/engagements/{eid}/letters", {"finding": types["duplicate_payment"]["id"], "lang": "en"})
        lid2 = ans["id"]
        a.call("PUT", f"/api/engagements/{eid}/letters/{lid2}", {"recipient": ["Sky Line Office Supplies LLC", "Al Quoz, Dubai"], "signature": ["Layla Haddad", "Rimal Trading LLC"]})
        s, r, _ = a.call("POST", f"/api/engagements/{eid}/letters/{lid2}/approve", {})
        self.assertEqual((s, r.get("detail")), (403, "maker_checker"))
        c = Client(self.base)
        s, r, _ = c.call("POST", "/api/login", {"email": "reviewer@firm.example", "password": "Checker-Pass-2026"})
        self.assertEqual(s, 200)
        s, r, _ = c.call("POST", f"/api/engagements/{eid}/letters/{lid2}/approve", {})
        self.assertEqual((s, r["status"]), (200, "approved"))
        # A reviewer cannot upload or run analysis.
        s, r, _ = c.call("POST", f"/api/engagements/{eid}/run", {})
        self.assertEqual(s, 403)

    def test_team_invites(self):
        a = Client(self.base)
        a.call("POST", "/api/register", {"email": "partner@team.example", "password": "Dubai-Lead-2026x", "name": "Layla", "org": "Team Audit"})
        s, cl, _ = a.call("POST", "/api/clients", {"name": "Rimal Trading LLC", "trn": "100111222300003", "address": "Business Bay, Dubai", "emirate": "Dubai", "email": "f@rimal.example"})
        s, eng, _ = a.call("POST", "/api/engagements", {"client_id": cl["id"], "name": "Oct", "period_start": "2026-10-01", "period_end": "2026-10-31"})
        # The admin invites a viewer; the link is one-time and names the organisation and role.
        s, inv, _ = a.call("POST", "/api/invites", {"email": " Viewer@Team.example ", "role": "viewer"})
        self.assertEqual((s, inv["email"], inv["role"]), (200, "viewer@team.example", "viewer"))
        s, lst, _ = a.call("GET", "/api/invites")
        self.assertEqual([i["email"] for i in lst], ["viewer@team.example"])
        self.assertNotIn("token", lst[0])
        v = Client(self.base)
        s, info, _ = v.call("GET", f"/api/invite/{inv['token']}")
        self.assertEqual((s, info["org"], info["role"], info["has_account"]), (200, "Team Audit", "viewer", False))
        s, r, _ = v.call("POST", f"/api/invite/{inv['token']}/accept", {"name": "Sara", "password": "short"})
        self.assertEqual(s, 400)
        s, r, _ = v.call("POST", f"/api/invite/{inv['token']}/accept", {"name": "Sara", "password": "Desert-Look-2026"})
        self.assertEqual(s, 200, r)
        s, me, _ = v.call("GET", "/api/me")
        self.assertEqual((me["org"]["name"], me["role"]), ("Team Audit", "viewer"))
        # A viewer can look and ask, but not change anything.
        s, r, _ = v.call("GET", f"/api/engagements/{eng['id']}")
        self.assertEqual(s, 200)
        for m, path, body in (("POST", f"/api/engagements/{eng['id']}/run", {}), ("POST", "/api/invites", {"email": "x@y.example", "role": "admin"}),
                              ("POST", "/api/clients", {"name": "X"})):
            s, r, _ = v.call(m, path, body)
            self.assertEqual(s, 403, path)
        # The link cannot be used twice, and the invite is no longer pending.
        s, r, _ = Client(self.base).call("POST", f"/api/invite/{inv['token']}/accept", {"name": "Eve", "password": "Another-Pass-2026"})
        self.assertEqual(s, 404)
        s, lst, _ = a.call("GET", "/api/invites")
        self.assertEqual(lst, [])
        # Promote to auditor; the change applies at once.
        s, ms, _ = a.call("GET", "/api/members")
        sara = next(m for m in ms if m["email"] == "viewer@team.example")
        self.assertEqual(a.call("PUT", f"/api/members/{sara['id']}", {"role": "auditor"})[0], 200)
        s, me, _ = v.call("GET", "/api/me")
        self.assertIn("run_analysis", me["can"])
        # The last admin cannot be removed or demoted.
        admin = next(m for m in ms if m["email"] == "partner@team.example")
        s, r, _ = a.call("DELETE", f"/api/members/{admin['id']}")
        self.assertEqual((s, r["error"]), (400, "last_admin"))
        s, r, _ = a.call("PUT", f"/api/members/{admin['id']}", {"role": "viewer"})
        self.assertEqual((s, r["error"]), (400, "last_admin"))
        # Removing someone signs them out of the organisation immediately.
        self.assertEqual(a.call("DELETE", f"/api/members/{sara['id']}")[0], 200)
        self.assertEqual(v.call("GET", "/api/me")[0], 401)
        # An invite can be cancelled; its link then stops working.
        s, inv2, _ = a.call("POST", "/api/invites", {"email": "late@team.example", "role": "reviewer"})
        self.assertEqual(a.call("DELETE", f"/api/invites/{inv2['id']}")[0], 200)
        self.assertEqual(Client(self.base).call("GET", f"/api/invite/{inv2['token']}")[0], 404)
        # Someone who already has an account joins with their own password.
        o = Client(self.base)
        o.call("POST", "/api/register", {"email": "own@else.example", "password": "Gulf-Harbour-2026", "name": "Omar", "org": "Omar Co"})
        s, inv3, _ = a.call("POST", "/api/invites", {"email": "own@else.example", "role": "reviewer"})
        s, info, _ = o.call("GET", f"/api/invite/{inv3['token']}")
        self.assertTrue(info["has_account"])
        s, r, _ = o.call("POST", f"/api/invite/{inv3['token']}/accept", {"password": "wrong-pass-1"})
        self.assertEqual(s, 401)
        s, r, _ = o.call("POST", f"/api/invite/{inv3['token']}/accept", {"password": "Gulf-Harbour-2026"})
        self.assertEqual(s, 200)
        s, me, _ = o.call("GET", "/api/me")
        self.assertEqual((me["org"]["name"], me["role"]), ("Team Audit", "reviewer"))
        self.assertEqual(sorted(x["name"] for x in me["orgs"]), ["Omar Co", "Team Audit"])
        own = next(x for x in me["orgs"] if x["name"] == "Omar Co")
        self.assertEqual(o.call("PUT", "/api/me/org", {"org_id": own["id"]})[0], 200)
        self.assertEqual(o.call("GET", "/api/me")[1]["org"]["name"], "Omar Co")
        self.assertEqual(v.call("PUT", "/api/me/org", {"org_id": own["id"]})[0], 401)
        s, trail, _ = a.call("GET", "/api/audit")
        acts = {e["action"] for e in trail["entries"]}
        self.assertTrue({"invite_sent", "invite_accepted", "invite_cancelled", "member_role_changed", "member_removed"} <= acts)

    def test_person_chooses_the_task(self):
        a = Client(self.base)
        s, r, _ = a.call("POST", "/api/register", {"email": "tasks@firm.example", "password": "Rimal-Choice-2026", "name": "Huda", "org": "Huda Audit"})
        self.assertEqual(s, 200, r)
        s, eng, _ = a.call("POST", "/api/demo", {})
        self.assertEqual(s, 200, eng)
        eid = eng["id"]
        s, run, _ = a.call("GET", f"/api/engagements/{eid}/run")
        self.assertIsNone(run)  # nothing runs on its own
        s, run, _ = a.call("POST", f"/api/engagements/{eid}/run", {"task": "reconcile"})
        self.assertEqual(s, 200, run)
        self.assertEqual(run["done"], ["reconcile"])
        self.assertIsNone(run["summary"]["findings"])
        self.assertNotIn("check_vat", [x["tool"] for x in run["trace"]])
        self.assertIn("run_task", {x["type"] for x in run["actions"]})
        s, ans, _ = a.call("POST", f"/api/engagements/{eid}/ask", {"question": "What are the discrepancies in the reconciliation?", "lang": "en"})
        self.assertIn("PO-8812", ans["text"])
        self.assertIn("INV-2026-0146", ans["text"])
        s, ans, _ = a.call("POST", f"/api/engagements/{eid}/ask", {"question": "Explain the VAT position", "lang": "en"})
        self.assertEqual(ans["actions"], [{"type": "run_task", "task": "vat"}])
        s, run, _ = a.call("POST", f"/api/engagements/{eid}/run", {"task": "audit"})
        self.assertEqual(run["done"], ["reconcile", "vat", "findings", "sample"])
        self.assertEqual(run["summary"]["findings"], 15)
        s, r, _ = a.call("POST", f"/api/engagements/{eid}/run", {"task": "nonsense"})
        self.assertEqual(s, 400)

    def test_setup_after_sign_up(self):
        for kind, extra, n_clients in (("sme", {}, 1), ("enterprise", {"entities": ["Rimal Logistics LLC", "Rimal Retail FZE"]}, 3), ("firm", {}, 0)):
            a = Client(self.base)
            s, r, _ = a.call("POST", "/api/register", {"email": f"owner-{kind}@setup.example", "password": "Setup-Strong-2026", "name": "Mariam"})
            self.assertEqual(s, 200, r)
            s, me, _ = a.call("GET", "/api/me")
            self.assertEqual((me["org"]["kind"], me["setup"]), ("new", None))
            s, r, _ = a.call("POST", "/api/setup", {"kind": kind, "name": "Rimal Holding", "trn": "12345", "emirate": "Dubai"})
            self.assertEqual((s, r.get("error")), (400, "trn_invalid"))
            s, r, _ = a.call("POST", "/api/setup", {"kind": kind, "name": "Rimal Holding", "trn": "100200300400500", "emirate": "Dubai",
                                                   "vat_period": "monthly", "fy_start": 4, "goals": ["vat", "nonsense"], **extra})
            self.assertEqual(s, 200, r)
            self.assertEqual(r["setup"]["goals"], ["vat"])
            s, me, _ = a.call("GET", "/api/me")
            self.assertEqual((me["org"]["kind"], me["org"]["name"], me["profile"]["emirate"]), (kind, "Rimal Holding", "Dubai"))
            s, cs, _ = a.call("GET", "/api/clients")
            self.assertEqual(len(cs), n_clients)
            s, es, _ = a.call("GET", "/api/engagements")
            self.assertEqual(len(es), 1 if kind != "firm" else 0)
            if kind != "firm":
                self.assertTrue(r["next"].endswith("/documents"))

    def test_bad_files_and_logins(self):
        a = Client(self.base)
        a.call("POST", "/api/register", {"email": "x@y.example", "password": "Strong-pass-2026", "name": "X", "org": "Y"})
        s, c, _ = a.call("POST", "/api/clients", {"name": "Test LLC"})
        s, e, _ = a.call("POST", "/api/engagements", {"client_id": c["id"], "name": "T"})
        s, r, _ = a.call("POST", f"/api/engagements/{e['id']}/documents", raw=b"MZ\x90\x00not a pdf", headers={"X-Filename": "invoice.pdf"})
        self.assertEqual((s, r["error"]), (400, "file_content"))
        s, r, _ = a.call("POST", f"/api/engagements/{e['id']}/documents", raw=b"abc", headers={"X-Filename": "run.exe"})
        self.assertEqual((s, r["error"]), (400, "file_type"))
        try:
            s, r, _ = a.call("POST", f"/api/engagements/{e['id']}/documents", raw=b"a" * (15 * 1024 * 1024 + 10), headers={"X-Filename": "big.csv"})
            self.assertEqual(s, 413)
        except urllib.error.URLError:
            pass  # the server refuses before reading the body and closes the connection
        z = Client(self.base)
        for _ in range(5):
            s, r, _ = z.call("POST", "/api/login", {"email": "x@y.example", "password": "wrong-password-1"})
        s, r, _ = z.call("POST", "/api/login", {"email": "x@y.example", "password": "Strong-pass-2026"})
        self.assertEqual((s, r["error"]), (401, "locked"))
        s, r, _ = z.call("GET", "/api/engagements")
        self.assertEqual(s, 401)


class Guard(unittest.TestCase):
    def test_model_numbers_are_checked(self):
        from dirhami.agent import verify_numbers
        ok, bad = verify_numbers("Marina Bay owes AED 8,000.00 on INV-2026-0142.", [{"difference": "8000.00"}])
        self.assertTrue(ok, bad)
        ok, bad = verify_numbers("Marina Bay owes AED 9,500.00.", [{"difference": "8000.00"}])
        self.assertFalse(ok)
        self.assertEqual(bad, ["9500"])

    def test_vat_rate_and_recovery_are_separate(self):
        from dirhami.money import FxTable
        from dirhami.vat import assess_line
        rec = {"id": "r1", "kind": "purchase_invoices", "date": "2026-10-14", "net": "2000.00", "vat": "100.00", "gross": "2100.00",
               "currency": "AED", "trn": "100456789000003", "category": "Client entertainment", "counterparty": "Restaurant LLC"}
        ln = assess_line(rec, "purchases", FxTable(), {}, None)
        self.assertEqual((ln["treatment"], ln["vat_due"], ln["recoverable"]), ("SR", "100.00", "0.00"))

    def test_money_parsing(self):
        from dirhami.money import parse_amount
        for raw, want in (("1,234.50", "1234.50"), ("(500.00)", "-500.00"), ("1 234,50", "1234.50"), ("AED 12,000", "12000"), ("١٢٣٫٤٥", "123.45")):
            self.assertEqual(parse_amount(raw), Decimal(want), raw)


if __name__ == "__main__":
    unittest.main()
