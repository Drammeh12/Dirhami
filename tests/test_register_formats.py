"""How published payment registers are really laid out.

The workbook below is a TEST FIXTURE built in code, copying the layout of a UK council
"payments over £500" report: a few title lines above the column headings, one row per
invoice line, a working sheet plus a redacted copy of it, and a lookup sheet of supplier
names. The names and amounts are invented for the test and are not real data.
"""
import io
import unittest

import openpyxl

from dirhami import agent, ingest, payments

HEAD = ["Payment Date", "Vendor Name", "Vendor Type", "Cost Centre Code", "Cost Centre Description", "Account Description",
        "Amount", "Payment Number", "Invoice Line Number", "Invoice Number", "Invoice Creation Date"]
ROWS = [
    # one invoice over two lines in one payment: one payment of 1,500, not two
    ["01-Oct-2026", "Test Builders Ltd", "Commercial", "C1", "HOUSING", "Repairs", 1000, 9001, 1, "TB-5001", "20-Sep-2026"],
    ["01-Oct-2026", "Test Builders Ltd", "Commercial", "C1", "HOUSING", "Repairs", 500, 9001, 2, "TB-5001", "20-Sep-2026"],
    # the same invoice paid again later, keyed with a different prefix
    ["20-Oct-2026", "Test Builders Ltd", "Commercial", "C1", "HOUSING", "Repairs", 1500, 9050, 1, "tb5001", "20-Sep-2026"],
    # monthly rent: invoices name October and November
    ["06-Oct-2026", "Test Lettings Ltd", "Commercial", "C2", "TEMP ACCOMMODATION", "Rent", 1291.98, 9002, 1, "GRS October 2026 A", "05-Oct-2026"],
    ["27-Oct-2026", "Test Lettings Ltd", "Commercial", "C2", "TEMP ACCOMMODATION", "Rent", 1291.98, 9060, 1, "GRS November 2026 A", "26-Oct-2026"],
    # weekly care, each week its own invoice
    ["07-Oct-2026", "Test Care Ltd", "Commercial", "C3", "ADULT SOCIAL CARE", "Home care", 2515.66, 9003, 1, "CARE-1704", "06-Oct-2026"],
    ["14-Oct-2026", "Test Care Ltd", "Commercial", "C3", "ADULT SOCIAL CARE", "Home care", 2515.66, 9020, 1, "CARE-1712", "13-Oct-2026"],
    # a date inside the invoice number is not a shared bill number
    ["15-Oct-2026", "Test Nursery Ltd", "Commercial", "C4", "EARLY YEARS", "Funding", 6022.62, 9030, 1, "12102026_AB1 SCH", "14-Oct-2026"],
    ["15-Oct-2026", "Test Nursery Ltd", "Commercial", "C4", "EARLY YEARS", "Funding", 4831.59, 9031, 1, "12102026_AB2 SCH", "14-Oct-2026"],
    # one case number, each payment with its own invoice number: two bills
    ["29-Oct-2026", "Test Chambers", "Commercial", "C6", "LEGAL SERVICES", "Counsel fees", 735, 9070, 1, "288404 / INV31479JM1", "20-Oct-2026"],
    ["30-Oct-2026", "Test Chambers", "Commercial", "C6", "LEGAL SERVICES", "Counsel fees", 735, 9071, 1, "288404 / 1060_AMA", "20-Oct-2026"],
    # a private person: the publisher withholds the name
    ["09-Oct-2026", "A Private Person", "Non Commercial Supplier", "C5", "CHILDREN", "Allowance", 700, 9040, 1, "P-1", "08-Oct-2026"],
]


def workbook() -> bytes:
    wb = openpyxl.Workbook()
    work = wb.active
    work.title = "Working"
    publish = wb.create_sheet("PUBLISH")
    for ws, redact in ((work, False), (publish, True)):
        ws.append([None, None, None, None, "Supplier Payments Exceeding Threshold Report"])
        ws.append([])
        ws.append(["Business Unit", "London Borough of Testshire", None, "From Payment Date", "01-Oct-2026", None, "Threshold Amount", 500])
        ws.append([])
        ws.append(HEAD)
        for r in ROWS:
            r = list(r)
            if redact and r[2] == "Non Commercial Supplier":
                r[1] = "Redacted"
            ws.append(r)
    look = wb.create_sheet("Known_Vendor_List")
    look.append(["Vendor Name", "Vendor Type"])
    look.append(["Test Builders Ltd", "Commercial"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def load():
    doc = ingest.ingest("payments-over-500-oct-2026.xlsx", workbook(), "d1")
    recs = []
    for i, r in enumerate(doc["records"]):
        r["id"], r["doc_name"] = f"r{i}", "payments-over-500-oct-2026.xlsx"
        recs.append(r)
    return doc, recs


class RegisterFormats(unittest.TestCase):
    def test_reads_only_the_redacted_sheet_under_the_real_headings(self):
        doc, recs = load()
        self.assertEqual(doc["kinds"], ["payments"])
        self.assertEqual(len(recs), len(ROWS))                      # not the working sheet, not the lookup sheet
        self.assertNotIn("A Private Person", str(recs))              # the withheld name is never read
        self.assertEqual(recs[0]["date"], "2026-10-01")
        self.assertEqual(recs[0]["counterparty"], "Test Builders Ltd")
        self.assertEqual(recs[0]["invoice_no"], "TB-5001")
        self.assertEqual(recs[0]["reference"], "9001")
        self.assertEqual({r["currency"] for r in recs}, {"GBP"})    # "London Borough" in the title lines

    def test_lines_are_grouped_and_only_the_real_repeat_is_raised(self):
        _, recs = load()
        reg = payments.Register(recs)
        builders = [it for it in reg.items if it["party"] == "Test Builders Ltd"]
        self.assertEqual(sorted(str(it["amount"]) for it in builders), ["1500.00", "1500.00"])
        ctx = {"records": recs, "documents": [{"id": "d1", "kinds": ["payments"]}], "org": {}, "period_end": "2026-10-31"}
        run = agent.analyse_engagement(ctx, "audit")
        found = [f for f in run["findings"] if f.get("verdict")]
        self.assertEqual([(f["verdict"], f["facts"]["party"], f["facts"]["amount"]) for f in found],
                         [("likely_duplicate", "Test Builders Ltd", "1500.00")])
        why = {(x["party"], x["reason"]) for x in run["rejected"]}
        self.assertIn(("Test Lettings Ltd", "regular_payment"), why)
        self.assertIn(("Test Care Ltd", "different_invoice_numbers"), why)
        self.assertIn(("Test Chambers", "different_invoice_numbers"), why)
        self.assertFalse(any(x["party"] == "Test Nursery Ltd" for x in run["rejected"]))  # never proposed
        self.assertFalse(any(x.get("party") == "Redacted" for x in run["rejected"]))


if __name__ == "__main__":
    unittest.main()


class BeforePaying(unittest.TestCase):
    """A payment run marked "not paid yet" is checked against what was paid before."""

    def test_flags_the_run_payment_and_nothing_already_settled(self):
        _, recs = load()
        history = [r for r in recs if not (r["counterparty"] == "Test Builders Ltd" and r["date"] == "2026-10-20")]
        run = [dict(r, to_pay=True) for r in recs if r["counterparty"] == "Test Builders Ltd" and r["date"] == "2026-10-20"]
        ctx = {"records": history + run, "documents": [{"id": "d1", "kinds": ["payments"]}], "org": {}, "period_end": "2026-10-31"}
        out = agent.analyse_engagement(ctx, "pay")
        found = [f for f in out["findings"] if f.get("verdict")]
        self.assertEqual([(f["type"], f["facts"]["party"], f["facts"]["amount"], f["facts"]["paid_dates"]) for f in found],
                         [("hold_payment_already_paid", "Test Builders Ltd", "1500.00", ["2026-10-01"])])
        self.assertEqual(found[0]["next_step"] if "next_step" in found[0] else found[0].get("step"), "hold_payment")
        # Payments already made are not raised again: only the run is checked.
        self.assertFalse(any(x["party"] == "Test Lettings Ltd" for x in out["rejected"]))
