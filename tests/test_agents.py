"""The agent team on a supplier payments register.

The register below is a TEST FIXTURE written for this test, in the column layout UK councils
use for their published "payments over £500". It is not real data and is never shown as such;
the demonstration uses a real published register.
"""
import unittest

from dirhami import agent, ingest

FIXTURE = """Body Name,Supplier Name,Payment Date,Transaction Number,Invoice Number,Expense Type,Amount (£)
Test Council,Acme Cleaning Ltd,03/10/2025,T1001,INV-0450,Cleaning,1250.00
Test Council,Acme Cleaning Ltd,24/10/2025,T1077,INV-450,Cleaning,1250.00
Test Council,Bright Print Ltd,06/10/2025,T1010,BP-77,Printing,800.00
Test Council,Bright Print Ltd,06/10/2025,T1011,BP-77,Printing,320.00
Test Council,Northway Tyres,08/10/2025,T1020,,Vehicle repairs,642.50
Test Council,Northway Tyres,18/10/2025,T1051,,Vehicle repairs,642.50
Test Council,Riverside Estates,01/08/2025,T0901,,Rent,5000.00
Test Council,Riverside Estates,01/09/2025,T0950,,Rent,5000.00
Test Council,Riverside Estates,01/10/2025,T1000,,Rent,5000.00
Test Council,Kestrel IT Ltd,09/10/2025,T1030,K-9,Software,2100.00
Test Council,Kestrel IT Ltd,15/10/2025,T1040,K-10,Software,2100.00
Test Council,Kestrel IT Ltd,20/10/2025,T1060,K-10R,Software refund,-2100.00
"""


def ctx():
    doc = ingest.ingest("supplier-payments-over-500-oct-2025.csv", FIXTURE.encode(), "d1")
    recs = []
    for i, r in enumerate(doc["records"]):
        r["id"], r["doc_name"] = f"r{i}", "supplier-payments-over-500-oct-2025.csv"
        recs.append(r)
    return {"records": recs, "documents": [{"id": "d1", "kinds": doc["kinds"]}], "org": {}, "period_end": "2025-10-31"}, doc


class AgentTeam(unittest.TestCase):
    def test_register_is_recognised_in_its_own_currency(self):
        c, doc = ctx()
        self.assertEqual(doc["kinds"], ["payments"])
        self.assertEqual({r["currency"] for r in c["records"]}, {"GBP"})
        self.assertEqual(c["records"][0]["counterparty"], "Acme Cleaning Ltd")

    def test_agents_find_verify_and_reject(self):
        c, _ = ctx()
        run = agent.analyse_engagement(c, "audit")
        by = {f["type"]: f for f in run["findings"] if f.get("verdict")}
        # The same invoice keyed two ways (INV-0450 / INV-450), same amount: likely paid twice.
        self.assertEqual(by["likely_duplicate_payment"]["counterparty"], "Acme Cleaning Ltd")
        self.assertEqual(by["likely_duplicate_payment"]["amount_aed"], "1250.00")
        self.assertEqual(by["likely_duplicate_payment"]["facts"]["currency"], "GBP")
        # Same supplier and amount ten days apart, not a pattern: a possible issue for a person to check.
        self.assertEqual(by["possible_duplicate_payment"]["counterparty"], "Northway Tyres")
        reasons = {(x.get("party"), x["reason"]) for x in run["rejected"]}
        self.assertIn(("Bright Print Ltd", "split_across_lines"), reasons)   # one invoice over two budget lines
        self.assertIn(("Riverside Estates", "regular_payment"), reasons)     # monthly rent
        self.assertIn(("Kestrel IT Ltd", "refunded"), reasons)               # repeat already refunded
        self.assertEqual(len([f for f in run["findings"] if f.get("verdict")]), 2)
        # Every verified finding points to rows that exist.
        ids = {r["id"] for r in c["records"]}
        for f in run["findings"]:
            self.assertTrue(all(e["record"] in ids for e in f["evidence"]))

    def test_the_trace_shows_who_did_what(self):
        c, _ = ctx()
        run = agent.analyse_engagement(c, "audit")
        agents = {s["agent"] for s in run["trace"]}
        self.assertTrue({"orchestrator", "documents", "discrepancy", "verifier", "report"} <= agents)
        codes = [s["summary"]["code"] for s in run["trace"] if s.get("summary")]
        self.assertIn("trace.handoff.question", codes, "the Verifier asked the Discrepancy agent before deciding")
        self.assertIn("trace.check_recurrence", codes)
        self.assertEqual(run["trace"][0]["tool"], "plan_work")
        self.assertEqual(run["trace"][-1]["tool"], "decide_next")
        self.assertEqual(run["summary"]["currency"], "GBP")

    def test_only_the_agents_a_task_needs_take_part(self):
        c, _ = ctx()
        run = agent.analyse_engagement(c, "reconcile")
        self.assertNotIn("discrepancy", run["team"])
        self.assertNotIn("vat", run["team"])


if __name__ == "__main__":
    unittest.main()
