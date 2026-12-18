"""The three typing slips the accuracy test found were missed (see reports/accuracy.md)."""
import unittest

from dirhami import payments as P


def row(i, inv, amount, d, ref, to_pay=False, party="Acme Supplies Ltd"):
    return {"id": i, "kind": "payments", "counterparty": party, "invoice_no": inv, "amount": amount, "date": d, "reference": ref,
            "description": "", "to_pay": to_pay}


def judge(recs):
    reg = P.Register(recs)
    out = []
    for c in P.candidates(recs, reg):
        v = P.verify(recs, c, reg)
        if v["verdict"] == "ask":
            c["recurrence"] = P.recurrence(recs, c, reg)
            v = P.verify(recs, c, reg)
        out.append((v["verdict"], v.get("reason")))
    return out


class Slips(unittest.TestCase):
    def test_letter_added_at_the_end_is_held(self):
        r = judge([row("a", "000056819-Aug-2026-1666", "500.00", "2026-08-10", "1"),
                   row("b", "000056819-Aug-2026-1666A", "500.00", "2026-09-05", "2", True)])
        self.assertEqual(r, [("likely_duplicate", "same_invoice_letter_added")])

    def test_amount_pence_apart_goes_to_a_person(self):
        r = judge([row("a", "SI114441", "640.00", "2026-08-10", "1"), row("b", "SI114441", "640.03", "2026-09-05", "2", True)])
        self.assertEqual(r, [("needs_human_review", "amounts_pence_apart")])

    def test_part_payment_is_still_cleared(self):
        r = judge([row("a", "SI114441", "640.00", "2026-08-10", "1"), row("b", "SI114441", "320.00", "2026-09-05", "2", True)])
        self.assertEqual(r, [("rejected", "split_across_lines")])

    def test_two_digits_swapped_goes_to_a_person(self):
        r = judge([row("a", "PKM2912", "900.00", "2026-08-20", "1"), row("b", "PKM9212", "900.00", "2026-09-05", "2", True)])
        self.assertEqual(r, [("needs_human_review", "invoice_numbers_one_slip_apart")])

    def test_swap_with_a_zero_inside_goes_to_a_person(self):
        r = judge([row("a", "TI082555", "900.00", "2026-08-20", "1"), row("b", "TI802555", "900.00", "2026-09-05", "2", True)])
        self.assertEqual(r, [("needs_human_review", "invoice_numbers_one_slip_apart")])

    def test_next_invoice_in_sequence_is_still_cleared(self):
        r = judge([row("a", "PKM2912", "900.00", "2026-08-20", "1"), row("b", "PKM2913", "900.00", "2026-09-05", "2", True)])
        self.assertEqual(r, [("rejected", "different_invoice_numbers")])


if __name__ == "__main__":
    unittest.main()
