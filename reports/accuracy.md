# Dirhami accuracy test: payment run check

Test date: 18 December 2026. Re-run it with `python3 tools/accuracy.py` (add `ACC_SEED=7` for the second sample).
The rules run on their own here: no AI model is used, so the numbers do not depend on one.

## The data

London Borough of Croydon's own published payments, used unchanged:

- August 2026, already paid: 9,256 rows
- September 2026 payment run: 10,604 rows

Source and limits: see `demo/croydon/SOURCE.md`. One council, two months.

## Test 1: does it catch repeats we know are there?

In a test copy only, we took real paid August bills and added them to the September run, as if someone were about to pay them again. Each copy is labelled with how it was changed. There were 8 kinds of change, 40 copies of each, in two separate random samples (seed 2026 and seed 7), so 80 copies per kind.

"Held" means Dirhami says hold the payment. "Flagged" means it asks a person to check. "Missed" means it said nothing.

| How the repeat was changed | Copies | Held | Flagged | Missed |
|---|---|---|---|---|
| Nothing: same invoice, same amount | 80 | 46 | 34 | 0 |
| Invoice number typed another way (case, spaces, dashes, zeros) | 80 | 43 | 37 | 0 |
| Letter added to the invoice number (like 1666A) | 80 | 80 | 0 | 0 |
| Supplier name written differently (Ltd / Limited, capitals) | 80 | 35 | 45 | 0 |
| No invoice number, same amount, within 30 days | 80 | 0 | 80 | 0 |
| No invoice number, same amount, 40 days later | 80 | 0 | 44 | 36 |
| Amount a few pence different | 80 | 0 | 80 | 0 |
| Two digits of the invoice number swapped | 80 | 0 | 31 | 49 |
| **All 640 planted repeats** | **640** | **204** | **351** | **85** |

**555 of 640 caught (86.7%)**: 204 held and 351 sent to a person to check.

### False alarms on planted bills

We also planted 80 control copies: real August bills with a new invoice number, as a genuine second bill from the same supplier would look. **None of the 80 were held or flagged.**

### Why some repeats were only flagged, not held

- **Exact repeats, flagged not held (34):** the bill's description has words that also appear on regular payments, such as "placement" or "fostering". Dirhami asks a person instead of holding. This is a deliberate choice: holding care payments in error has a cost too.
- **No invoice number:** without a number, two equal payments could be two real bills, so Dirhami never holds on amount alone. It flags.

### What it still misses, and why

- **Repeats more than 30 days apart with no invoice number (36 missed).** Dirhami only compares equal amounts within 30 days. A wider window would flag far more genuine regular payments.
- **Swapped digits that change the number of digits (49 missed).** The test often swapped a padding zero ("000196817" became "001096817"). Dirhami only matches swaps that keep the number's length. Matching wider "near" numbers would also match a supplier's next invoice in sequence, which is usually a genuine new bill.

## What changed because of this test

The first run, on sample seed 2026, caught **238 of 320**. Three gaps showed up, and each was fixed with a narrow rule:

1. **Letter added to the invoice number** was cleared as a different invoice (16 of 40 caught). Now held (40 of 40).
2. **A few pence different** on the same invoice was cleared as a part payment (0 of 40). Now sent to a person (40 of 40). Real part payments, which differ by more than £1, are still cleared.
3. **Two digits swapped** was cleared as a new bill (0 of 40). Now sent to a person when the swap keeps the number's length (15 of 40).

The same sample after the fixes caught **277 of 320**. The second sample (seed 7) was drawn only after the fixes were made, as a fresh check. It caught 278 of 320.

Each fix has its own test in `tests/test_payment_slips.py`. Those tests also check that a real part payment, and the next invoice in a sequence, are still cleared.

## Test 2: the real files, untouched

Dirhami compared the 10,604 September payments with the 9,256 already made.

| Result | Count |
|---|---|
| Held | 1 |
| Sent to a person to check | 1 |
| Look-alikes cleared, each with a written reason | 2,668 |

1. **Held: Coram Voice, £14,640.00.** Invoice VIVC0011640 was paid on 17 August, and VIVC0011640A is in the September run (2 September). Rows: August file row 526, September file row 240.
2. **Check: Ansacare Fostering Agency Ltd, £1,771.43.** Invoices 2354 and 2534, both in the September run (8 and 17 September). Rows 64 and 6771. This one first appeared after fix 3.

**Whether these two are real repeats is not known.** Nobody at Croydon has confirmed either one. They are flagged for a person to check, not proven. So this test cannot give a true false-alarm rate on real data. The two flags are 2 of 10,604 payments (0.02%).

## Limits of this test

- **The planted repeats are our own guesses** at how real repeats look. They are not repeats confirmed by a council.
- **One council, two months.** Other councils lay out their files differently.
- **The two samples share some suppliers** (161 of 360). They are different random draws, not fully separate.
- **The fixes were made after seeing the first sample's misses.** The second sample is the fairer check.

## Next steps

1. Run the same test on other councils' published payment files.
2. Ask Croydon, for example through a Freedom of Information request, whether the two flagged payments were repeats. That would give the first confirmed answer on real data.
