# Croydon Council payments: real public data for the "check before paying" demo

These two files are the London Borough of Croydon's own published lists of supplier
payments over £500, for August and September 2026 ("GL Supplier Payments Exceeding
Threshold Report"), downloaded from the council's open data page in December 2026.

- Only the sheet the council published is included. The values are exactly as published;
  each sheet was saved from Excel as CSV so that a small server can read it with little memory.
- Names the council withheld stay "Redacted", and Dirhami skips those lines.
- September was really paid. The demo replays it as if it had not been paid yet
  ("not paid yet" = `payment-run` in the file name), and checks it against August.
- What Dirhami flags here is a lead for a person to check, never proof of a duplicate
  or of anything wrong. The October 2026 file is not included.
