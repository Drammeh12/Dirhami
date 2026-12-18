"""The real Croydon demo files read correctly and the check before paying holds the Coram Voice payment."""
import os
import unittest

from dirhami import agent, ingest

HERE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "demo", "croydon")


class CroydonDemo(unittest.TestCase):
    def test_september_run_is_checked_against_august(self):
        files = sorted((f for f in os.listdir(HERE) if f.endswith(".csv")), key=lambda f: "payment-run" in f)
        self.assertEqual(len(files), 2)
        recs = []
        for fn in files:
            with open(os.path.join(HERE, fn), "rb") as fh:
                d = ingest.ingest(fn, fh.read(), fn[:8])
            self.assertEqual(d["kinds"], ["payments"])
            to_pay = "payment-run" in fn
            for i, r in enumerate(d["records"]):
                r["id"], r["doc_name"] = f"{'s' if to_pay else 'a'}{i}", fn
                if to_pay:
                    r["to_pay"] = True
                recs.append(r)
        self.assertEqual(len(recs), 19860)
        self.assertTrue(all(r["currency"] == "GBP" for r in recs))
        run = agent.analyse_engagement({"records": recs, "documents": [{"id": "x", "kinds": ["payments"]}], "org": {}, "period_end": "2026-09-30"}, "pay")
        held = [f for f in run["findings"] if f.get("verdict") and f["type"] == "hold_payment_already_paid"]
        self.assertEqual([(f["facts"]["party"], str(f["facts"]["amount"])) for f in held], [("Coram Voice", "14640.00")])
        # One pair is not held but left for a person: invoice numbers 2354 and 2534, two digits swapped.
        review = [(f["facts"]["party"], f["facts"]["reason"]) for f in run["findings"] if f["type"] == "payment_needs_review"]
        self.assertEqual(review, [("Ansacare Fostering Agency Ltd", "invoice_numbers_one_slip_apart")])
        self.assertEqual(len(run["rejected"]), 2668)


if __name__ == "__main__":
    unittest.main()
