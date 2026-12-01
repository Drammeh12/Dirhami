"""Make the synthetic UAE demo documents for Rimal Trading LLC (a fictional company).

Every company, person, bank and TRN here is invented. The files deliberately contain
the problems a real October close would turn up, so the agent has something true to find.
Run:  python3 demo/make_demo.py  ->  writes demo/files/*
"""
from __future__ import annotations

import csv
import os
from decimal import Decimal as D

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "files")

ORG = {"name": "Rimal Trading LLC", "trn": "100111222300003", "address": "Office 1204, Bay Square, Business Bay, Dubai, UAE",
       "emirate": "Dubai", "email": "finance@rimal-trading.example"}

OPENING = D("250000.00")
# (date, description, reference, debit, credit)
BANK = [
    ("02/10/2026", "WPS salary transfer September", "WPS-0926", "38500.00", None),
    ("03/10/2026", "Cheque 000425 office rent Q4 Marina Heights Properties", "CHQ-000425", "30000.00", None),
    ("06/10/2026", "Card settlement PO-8810 Gulfpay Merchant Services", "PO-8810", None, "9412.20"),
    ("07/10/2026", "Inward transfer Marina Bay Contracting LLC INV-2026-0142", "TT-77102", None, "42000.00"),
    ("09/10/2026", "Transfer to Sky Line Office Supplies SL-5531", "TRF-30911", "4200.00", None),
    ("12/10/2026", "Transfer to Al Waha Facilities Management FM-2210", "TRF-30912", "15750.00", None),
    ("13/10/2026", "Card settlement PO-8811 Gulfpay Merchant Services", "PO-8811", None, "11850.75"),
    ("14/10/2026", "Inward transfer Desert Rose Hospitality INV-2026-0143", "TT-77188", None, "31500.00"),
    ("15/10/2026", "Card purchase Seven Seas Restaurant", "CARD-4411", "2100.00", None),
    ("16/10/2026", "SWIFT inward Nordsee Handels GmbH USD 20,000.00 INV-2026-0145", "SWIFT-20991", None, "73450.00"),
    ("19/10/2026", "SWIFT outward CloudCore Software Ltd INV-7731 USD 2,400.00", "SWIFT-O-5521", "8814.00", None),
    ("20/10/2026", "Inward transfer Palm Fitness Clubs INV-2026-0146", "TT-77240", None, "21000.00"),
    ("21/10/2026", "Transfer to Golden Sands Printing GS-889", "TRF-30940", "6300.00", None),
    ("22/10/2026", "Direct debit Speedway Car Rentals SCR-1187", "DD-1187", "3675.00", None),
    ("23/10/2026", "Transfer to Sky Line Office Supplies SL-5531", "TRF-30957", "4200.00", None),
    ("26/10/2026", "Inward transfer Blue Lagoon Events INV-2026-0147", "TT-77301", None, "8380.00"),
    ("28/10/2026", "Transfer to M. Rahman", "TRF-30968", "45000.00", None),
    ("30/10/2026", "Direct debit City Utilities electricity and water", "DD-UTIL-10", "2846.30", None),
    ("31/10/2026", "Bank charges October 2026", "CHG-1026", "157.50", None),
]

# The company's own cash book (bank account 1010). Differences from the bank are deliberate.
LEDGER = [
    ("2026-10-02", "Salaries payable", "September salaries via WPS", "WPS-0926", None, "38500.00"),
    ("2026-10-03", "Rent expense", "Office rent Q4 2026 Marina Heights Properties", "CHQ-000425", None, "30000.00"),
    ("2026-10-04", "Accounts receivable", "Receipt Desert Rose Hospitality INV-2026-0143", "INV-2026-0143", "31500.00", None),
    ("2026-10-06", "Card clearing", "Gulfpay payout PO-8810", "PO-8810", "9412.20", None),
    ("2026-10-07", "Accounts receivable", "Receipt Marina Bay Contracting INV-2026-0142", "INV-2026-0142", "42000.00", None),
    ("2026-10-09", "Accounts payable", "Payment Sky Line Office Supplies SL-5531", "SL-5531", None, "4200.00"),
    ("2026-10-12", "Accounts payable", "Payment Al Waha Facilities FM-2210", "FM-2210", None, "15750.00"),
    ("2026-10-13", "Card clearing", "Gulfpay payout PO-8811", "PO-8811", "11850.75", None),
    ("2026-10-15", "Entertainment", "Client dinner Seven Seas Restaurant", "SSR-3302", None, "2100.00"),
    ("2026-10-16", "Accounts receivable", "Receipt Nordsee Handels GmbH INV-2026-0145", "INV-2026-0145", "73450.00", None),
    ("2026-10-19", "Software subscriptions", "CloudCore Software subscription INV-7731", "INV-7731", None, "8814.00"),
    ("2026-10-20", "Accounts receivable", "Receipt Palm Fitness Clubs INV-2026-0146", "INV-2026-0146", "12000.00", None),
    ("2026-10-21", "Printing and stationery", "Golden Sands Printing GS-889", "GS-889", None, "6300.00"),
    ("2026-10-22", "Motor vehicle lease", "Speedway Car Rentals SCR-1187", "SCR-1187", None, "3675.00"),
    ("2026-10-26", "Accounts receivable", "Receipt Blue Lagoon Events INV-2026-0147", "INV-2026-0147", "8380.00", None),
    ("2026-10-27", "Card clearing", "Gulfpay payout PO-8812", "PO-8812", "14205.30", None),
    ("2026-10-28", "Consultancy fees", "Consultancy fee M. Rahman", "TRF-30968", None, "45000.00"),
    ("2026-10-30", "Accounts payable", "Cheque 000431 Al Waha Facilities FM-2231", "CHQ-000431", None, "1575.00"),
    ("2026-10-30", "Utilities", "Electricity and water October", "DD-UTIL-10", None, "2846.30"),
]

SALES = [
    ("INV-2026-0142", "2026-10-01", "2026-10-15", "Marina Bay Contracting LLC", "100789012300003", "Dubai", "AED", "47619.05", "5%", "2380.95", "50000.00"),
    ("INV-2026-0143", "2026-10-02", "2026-10-16", "Desert Rose Hospitality LLC", "100890123400003", "Abu Dhabi", "AED", "30000.00", "5%", "1500.00", "31500.00"),
    ("INV-2026-0144", "2026-10-08", "2026-10-22", "Oasis Retail Group LLC", "100901234500003", "Sharjah", "AED", "12000.00", "5%", "600.00", "12600.00"),
    ("INV-2026-0145", "2026-10-09", "2026-10-23", "Nordsee Handels GmbH (Germany)", "", "Export", "USD", "20000.00", "0%", "0.00", "20000.00"),
    ("INV-2026-0146", "2026-10-12", "2026-10-26", "Palm Fitness Clubs LLC", "101012345600003", "Dubai", "AED", "20000.00", "5%", "1000.00", "21000.00"),
    ("INV-2026-0147", "2026-10-15", "2026-10-29", "Blue Lagoon Events LLC", "101123456700003", "Ajman", "AED", "8000.00", "5%", "380.00", "8380.00"),
    ("POS-2026-10", "2026-10-31", "2026-10-31", "Retail card sales (various customers)", "", "Dubai", "AED", "34457.14", "5%", "1722.86", "36180.00"),
]

PURCHASES = [
    ("SL-5531", "2026-10-02", "Sky Line Office Supplies LLC", "100234567800003", "Office supplies", "AED", "4000.00", "200.00", "4200.00", "Standard rated"),
    ("FM-2210", "2026-10-05", "Al Waha Facilities Management LLC", "100345678900003", "Building maintenance", "AED", "15000.00", "750.00", "15750.00", "Standard rated"),
    ("LL-Q4-2026", "2026-10-01", "Marina Heights Properties LLC", "100445566700003", "Office rent Q4 2026", "AED", "28571.43", "1428.57", "30000.00", "Standard rated"),
    ("SSR-3302", "2026-10-14", "Seven Seas Restaurant LLC", "100456789000003", "Client entertainment", "AED", "2000.00", "100.00", "2100.00", "Standard rated"),
    ("INV-7731", "2026-10-18", "CloudCore Software Ltd (Ireland)", "", "Software subscription (imported service)", "USD", "2400.00", "0.00", "2400.00", "Imported service"),
    ("GS-889", "2026-10-19", "Golden Sands Printing LLC", "", "Printing", "AED", "6000.00", "300.00", "6300.00", "Standard rated"),
    ("SCR-1187", "2026-10-20", "Speedway Car Rentals LLC", "100567890100003", "Motor vehicle lease, managing director's car", "AED", "3500.00", "175.00", "3675.00", "Standard rated"),
    ("FM-2231", "2026-10-28", "Al Waha Facilities Management LLC", "100345678900003", "Building maintenance", "AED", "1500.00", "75.00", "1575.00", "Standard rated"),
    ("UTL-1026", "2026-10-29", "City Utilities", "100678901200003", "Electricity and water", "AED", "2710.76", "135.54", "2846.30", "Standard rated"),
]

PROVIDER = [
    ("PO-8810", "2026-10-06", "payout", "9600.00", "187.80", "9412.20", "AED", "Card sales 29 Sep to 5 Oct"),
    ("PO-8811", "2026-10-13", "payout", "12090.00", "239.25", "11850.75", "AED", "Card sales 6 to 12 Oct"),
    ("PO-8812", "2026-10-27", "payout", "14490.00", "284.70", "14205.30", "AED", "Card sales 13 to 26 Oct"),
]


def _pdf_table(path, title, subtitle, header, rows, widths):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    doc = SimpleDocTemplate(path, pagesize=A4, leftMargin=36, rightMargin=36, topMargin=40, bottomMargin=40)
    ss = getSampleStyleSheet()
    from reportlab.lib.styles import ParagraphStyle
    cell = ParagraphStyle("cell", fontName="Helvetica", fontSize=7.6, leading=9)
    rows = [[Paragraph(c, cell) if i == 1 else c for i, c in enumerate(r)] for r in rows]
    t = Table([header] + rows, colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle([("FONT", (0, 0), (-1, -1), "Helvetica", 7.6), ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 7.6),
                           ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#9aa4b5")), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8ecf4")),
                           ("ALIGN", (3, 1), (-1, -1), "RIGHT"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]))
    doc.build([Paragraph(title, ss["Title"]), Paragraph(subtitle, ss["Normal"]), Spacer(1, 10), t])


def _pdf_text(path, lines):
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(path, pagesize=A4)
    y = 800
    for size, text in lines:
        c.setFont("Helvetica-Bold" if size > 11 else "Helvetica", size)
        c.drawString(50, y, text)
        y -= size + 9
    c.save()


def money(s):
    return f"{D(s):,.2f}"


def make():
    os.makedirs(OUT, exist_ok=True)
    # 1. Bank statement (PDF with a ruled table)
    bal, rows = OPENING, []
    for d, desc, ref, dr, cr in BANK:
        bal = bal - D(dr or 0) + D(cr or 0)
        rows.append([d, desc, ref, money(dr) if dr else "", money(cr) if cr else "", money(bal)])
    _pdf_table(os.path.join(OUT, "bank_statement_oct2026.pdf"), "Gulf Horizon Bank (fictional)",
               f"Statement of account: Rimal Trading LLC, current account AE07 0000 0000 1234 5678 901 (AED). "
               f"Period 1 to 31 October 2026. Opening balance AED {money(OPENING)}. Closing balance AED {money(bal)}.",
               ["Date", "Description", "Reference", "Debit", "Credit", "Balance"], rows, [52, 222, 66, 58, 58, 66])
    # 2. General ledger (Excel)
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Bank 1010"
    ws.append(["Rimal Trading LLC: general ledger, account 1010 Gulf Horizon Bank, October 2026"])
    ws.append([])
    ws.append(["Date", "Account", "Description", "Reference", "Debit", "Credit"])
    for d, acc, desc, ref, dr, cr in LEDGER:
        ws.append([d, acc, desc, ref, float(dr) if dr else None, float(cr) if cr else None])
    wb.save(os.path.join(OUT, "general_ledger_oct2026.xlsx"))
    # 3. Sales invoice register (Excel)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Sales invoices"
    ws.append(["Invoice No", "Invoice Date", "Due Date", "Customer", "Customer TRN", "Emirate", "Currency", "Net", "VAT Rate", "VAT", "Total"])
    for r in SALES:
        ws.append(list(r[:7]) + [float(r[7]), r[8], float(r[9]), float(r[10])])
    wb.save(os.path.join(OUT, "sales_invoices_oct2026.xlsx"))
    # 4. Purchase invoice register (CSV)
    with open(os.path.join(OUT, "purchase_invoices_oct2026.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Invoice No", "Invoice Date", "Supplier", "Supplier TRN", "Category", "Currency", "Net", "VAT", "Total", "VAT Treatment"])
        w.writerows(PURCHASES)
    # 5. Payment provider settlement report (CSV)
    with open(os.path.join(OUT, "gulfpay_settlements_oct2026.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Payout ID", "Date", "Type", "Gross", "Fees", "Net", "Currency", "Description"])
        w.writerows(PROVIDER)
    # 6. Three single invoices as PDFs
    _pdf_text(os.path.join(OUT, "INV-2026-0142.pdf"), [
        (16, "TAX INVOICE"), (10, "Supplier: Rimal Trading LLC"), (10, "Office 1204, Bay Square, Business Bay, Dubai, UAE"),
        (10, "TRN: 100111222300003"), (10, "Bill to: Marina Bay Contracting LLC"), (10, "Customer TRN: 100789012300003"),
        (10, "Invoice No: INV-2026-0142"), (10, "Date: 01/10/2026"), (10, "Place of supply: Dubai"), (10, "Currency: AED"),
        (10, "Supply and installation of site office equipment"), (10, "Taxable amount: 47,619.05"), (10, "VAT @ 5%: 2,380.95"),
        (10, "Total amount due: 50,000.00"), (10, "Payment due by 15/10/2026 to Gulf Horizon Bank, Rimal Trading LLC.")])
    _pdf_text(os.path.join(OUT, "GS-889.pdf"), [
        (16, "TAX INVOICE"), (10, "From: Golden Sands Printing LLC"), (10, "Al Quoz Industrial Area 3, Dubai"),
        (10, "To: Rimal Trading LLC"), (10, "Invoice No: GS-889"), (10, "Date: 19/10/2026"), (10, "Brochures and catalogues, 5,000 copies"),
        (10, "Subtotal: 6,000.00"), (10, "VAT 5%: 300.00"), (10, "Total amount payable: 6,300.00")])
    _pdf_text(os.path.join(OUT, "CloudCore-INV-7731.pdf"), [
        (16, "INVOICE"), (10, "From: CloudCore Software Ltd, Dublin, Ireland"), (10, "To: Rimal Trading LLC, Dubai, UAE"),
        (10, "Invoice No: INV-7731"), (10, "Date: 18/10/2026"), (10, "Currency: USD"), (10, "Annual platform subscription, 12 seats"),
        (10, "Subtotal: 2,400.00"), (10, "Tax: 0.00"), (10, "Total amount due: 2,400.00")])
    return OUT


if __name__ == "__main__":
    print("wrote", make())
