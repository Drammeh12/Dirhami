"""Exports: Excel workpapers, editable Word letters, and print-ready HTML that becomes a
PDF (rendered by a headless browser so Arabic is shaped and joined correctly)."""
from __future__ import annotations

import html
import io
import os
import zipfile
from datetime import date, datetime, timezone
from decimal import Decimal

from .i18n import t, html_arabic_digits, arabic_digits
from .letters import fdate
from .present import evidence_text, finding_text, money

WEB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web")
E = html.escape


# ---------------------------------------------------------------- Excel
def xlsx_workpapers(ctx: dict, run: dict, lang: str) -> bytes:
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    wb = openpyxl.Workbook()
    rtl = lang == "ar"
    head = Font(bold=True, color="FFFFFF")
    fill = PatternFill("solid", fgColor="0B2266")
    ix = {r["id"]: r for r in ctx["records"]}

    def sheet(title, header, rows, widths=None, first=False):
        ws = wb.active if first else wb.create_sheet()
        ws.title = title[:31]
        ws.sheet_view.rightToLeft = rtl
        ws.append(header)
        for c in ws[1]:
            c.font, c.fill, c.alignment = head, fill, Alignment(vertical="center", wrap_text=True)
        for r in rows:
            ws.append(r)
        for i, w in enumerate(widths or [18] * len(header), start=1):
            ws.column_dimensions[get_column_letter(i)].width = w
        ws.freeze_panes = "A2"
        return ws

    def num(v):
        return float(Decimal(v)) if v not in (None, "") else None

    S = run["summary"]
    sheet(t(lang, "rep.summary"), [t(lang, "rep.item"), t(lang, "rep.value")], [
        [t(lang, "rep.client"), ctx.get("client_name")], [t(lang, "rep.engagement"), ctx.get("name")],
        [t(lang, "rep.period"), f"{ctx.get('period_start') or ''} – {ctx.get('period_end') or ''}"],
        [t(lang, "rep.documents"), S["documents"]], [t(lang, "rep.records"), S["records"]], [t(lang, "rep.findings"), S["findings"]],
        [t(lang, "sev.high"), S["high"]], [t(lang, "sev.medium"), S["medium"]], [t(lang, "rep.low_info"), S["low"]],
        [t(lang, "rep.at_stake"), num(S["at_stake"])], [t(lang, "rep.recoverable"), num(S["recoverable"])], [t(lang, "rep.vat_payable"), num(S["vat_payable"])],
        [t(lang, "rep.generated"), datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")]], [34, 40], first=True)
    rows = []
    for n, f in enumerate(run["findings"], start=1):
        ft = finding_text(f, lang)
        rows.append([n, ft["severity"], f["risk"], ft["title"], num(f["amount_aed"]), ft["why"], ft["step"],
                     "\n".join(evidence_text(e, lang) for e in f["evidence"]), t(lang, "status." + f.get("status", "open")), f.get("note") or ""])
    ws = sheet(t(lang, "rep.findings"), ["#", t(lang, "rep.severity"), t(lang, "rep.risk"), t(lang, "rep.finding"), t(lang, "rep.amount_aed"),
               t(lang, "rep.why"), t(lang, "rep.next_step"), t(lang, "rep.evidence"), t(lang, "rep.status"), t(lang, "rep.note")], rows,
               [5, 10, 7, 46, 14, 50, 40, 46, 12, 30])
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")
    bl = run["recon"].get("bank_vs_ledger")
    if bl:
        rows = []
        for m in bl["matched"]:
            b, l = ix[m["bank"]], ix[m["ledger"]]
            rows.append([b["date"], b.get("reference"), b.get("description"), num(b["amount"]), l["date"], l.get("reference"), num(l["amount"]), t(lang, "rule." + m["rule"]), m["date_gap"]])
        for m in bl["mismatched"]:
            b, l = ix[m["bank"]], ix[m["ledger"]]
            rows.append([b["date"], b.get("reference"), b.get("description"), num(b["amount"]), l["date"], l.get("reference"), num(l["amount"]), t(lang, "rule." + m["rule"]), ""])
        for i in bl["bank_only"]:
            b = ix[i]
            rows.append([b["date"], b.get("reference"), b.get("description"), num(b["amount"]), "", "", None, t(lang, "rule.bank_only"), ""])
        for i in bl["ledger_only"]:
            l = ix[i]
            rows.append(["", "", l.get("description"), None, l["date"], l.get("reference"), num(l["amount"]), t(lang, "rule.ledger_only"), ""])
        sheet(t(lang, "rep.bank_ledger"), [t(lang, "rep.bank_date"), t(lang, "rep.bank_ref"), t(lang, "rep.description"), t(lang, "rep.bank_amount"),
              t(lang, "rep.ledger_date"), t(lang, "rep.ledger_ref"), t(lang, "rep.ledger_amount"), t(lang, "rep.match_rule"), t(lang, "rep.days_apart")], rows,
              [12, 14, 46, 14, 12, 16, 14, 30, 10])
    for key, items in (("rep.receivables", run["recon"].get("receivables", [])), ("rep.payables", run["recon"].get("payables", []))):
        rows = [[i.get("invoice_no"), i.get("counterparty"), i.get("currency"), num(i.get("gross")), num(i["expected_aed"]), i["conversion"]["source"],
                 num(i.get("received_aed")), num(i.get("difference_aed")), t(lang, "inv." + (i.get("status") or "card_summary"))]
                for i in items if not i.get("card_summary")]
        sheet(t(lang, key), [t(lang, "rep.invoice"), t(lang, "rep.party"), t(lang, "rep.currency"), t(lang, "rep.original_amount"), t(lang, "rep.expected_aed"),
              t(lang, "rep.rate_source"), t(lang, "rep.settled_aed"), t(lang, "rep.difference_aed"), t(lang, "rep.status")], rows, [16, 34, 8, 14, 14, 20, 14, 14, 18])
    rows = []
    for ln in run["vat"]["lines"]:
        rec = ix[ln["record"]]
        rows.append([t(lang, "side." + ln["side"]), ln.get("invoice_no"), ln.get("party"), ln.get("date"), rec.get("doc_name"), ln["currency"], num(ln.get("net")),
                     num(ln["net_aed"]), ln.get("treatment"), ln.get("box"), ln.get("method"), num(ln.get("vat_stated")), num(ln.get("vat_due")),
                     num(ln.get("recoverable")), t(lang, "vstat." + ln["status"]), "; ".join(t(lang, "reason." + r["code"]) for r in ln.get("reasons", [])),
                     "; ".join(r.get("ref", "") for r in ln.get("reasons", []) if r.get("ref")), ln["rules_version"]])
    sheet(t(lang, "rep.vat_working"), [t(lang, "rep.side"), t(lang, "rep.invoice"), t(lang, "rep.party"), t(lang, "rep.date"), t(lang, "rep.source"),
          t(lang, "rep.currency"), t(lang, "rep.original_amount"), t(lang, "rep.net_aed"), t(lang, "rep.treatment"), t(lang, "rep.box"), t(lang, "rep.method"),
          t(lang, "rep.vat_stated"), t(lang, "rep.vat_due"), t(lang, "rep.vat_recoverable"), t(lang, "rep.status"), t(lang, "rep.reasons"), t(lang, "rep.law"),
          t(lang, "rep.rules_version")], rows, [10, 16, 30, 11, 28, 8, 13, 13, 8, 6, 46, 12, 12, 12, 16, 46, 46, 16])
    r = run["vat"]["return"]
    rows = [[k, t(lang, "box." + k), num(r[k].get("amount")) if "amount" in r[k] else None, num(r[k]["vat"])]
            for k in ("1a", "1b", "1c", "1d", "1e", "1f", "1g", "2", "3", "4", "5", "6", "7", "8", "9", "10", "11", "12", "13", "14")]
    rows.append(["", t(lang, "rep.draft_note"), None, None])
    sheet(t(lang, "rep.vat201"), [t(lang, "rep.box"), t(lang, "rep.description"), t(lang, "rep.amount_aed"), t(lang, "rep.vat_aed")], rows, [6, 58, 16, 16])
    sm = run.get("sample") or {}
    rows = [[i.get("date"), i.get("reference"), i.get("description"), num(i["amount"]), i["score"], "; ".join(t(lang, "why." + w["code"]) for w in i["why"]), ""]
            for i in sm.get("items", [])]
    sheet(t(lang, "rep.sample"), [t(lang, "rep.date"), t(lang, "rep.reference"), t(lang, "rep.description"), t(lang, "rep.amount_aed"), t(lang, "rep.score"),
          t(lang, "rep.why_selected"), t(lang, "rep.test_result")], rows, [12, 16, 46, 14, 8, 50, 30])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ---------------------------------------------------------------- Word (.docx), no dependencies
def docx_letter(L: dict) -> bytes:
    rtl = L["dir"] == "rtl"
    font = "IBM Plex Sans Arabic" if rtl else "Calibri"

    def run_(text, bold=False, size=22):
        props = f'<w:rFonts w:ascii="{font}" w:hAnsi="{font}" w:cs="{font}"/>' + ("<w:b/><w:bCs/>" if bold else "") + f'<w:sz w:val="{size}"/><w:szCs w:val="{size}"/>' + ("<w:rtl/>" if rtl else "")
        return f'<w:r><w:rPr>{props}</w:rPr><w:t xml:space="preserve">{E(text)}</w:t></w:r>'

    def para(text="", bold=False, size=22, after=120, align=None):
        ppr = ("<w:bidi/>" if rtl else "") + f'<w:spacing w:after="{after}"/>' + (f'<w:jc w:val="{align}"/>' if align else "")
        runs = "".join(run_(line, bold, size) + ('<w:r><w:br/></w:r>' if i < len(text.split("\n")) - 1 else "") for i, line in enumerate(text.split("\n")))
        return f"<w:p><w:pPr>{ppr}</w:pPr>{runs}</w:p>"

    body = []
    for line in L["sender"]:
        body.append(para(line, bold=line == L["sender"][0], after=0))
    body.append(para(""))
    body.append(para(f"{L['date_label']}: {L['date']}", after=0))
    body.append(para(f"{L['ref_label']}: {L['ref']}"))
    for line in L["recipient"]:
        body.append(para(line, bold=line == L["recipient"][0], after=0))
    body.append(para(""))
    body.append(para(f"{L['subject_label']}: {L['subject']}", bold=True, size=24))
    body.append(para(L["salutation"]))
    for p in L["paragraphs"]:
        body.append(para(p, after=160))
    if L["facts"]:
        rows = "".join(
            f'<w:tr><w:tc><w:tcPr><w:tcW w:w="3600" w:type="dxa"/></w:tcPr>{para(k, bold=True, after=40)}</w:tc>'
            f'<w:tc><w:tcPr><w:tcW w:w="5400" w:type="dxa"/></w:tcPr>{para(v, after=40)}</w:tc></w:tr>' for k, v in L["facts"])
        body.append(f'<w:tbl><w:tblPr>{"<w:bidiVisual/>" if rtl else ""}<w:tblW w:w="9000" w:type="dxa"/><w:tblBorders>'
                    '<w:top w:val="single" w:sz="4" w:color="B8C2D6"/><w:bottom w:val="single" w:sz="4" w:color="B8C2D6"/>'
                    '<w:insideH w:val="single" w:sz="4" w:color="DDE3EE"/></w:tblBorders></w:tblPr>'
                    f'<w:tblGrid><w:gridCol w:w="3600"/><w:gridCol w:w="5400"/></w:tblGrid>{rows}</w:tbl>')
        body.append(para(""))
    body.append(para(L["deadline"]))
    if L.get("evidence_note"):
        body.append(para(L["evidence_note"]))
    body.append(para(L["closing"]))
    body.append(para(""))
    for line in L["signature"]:
        body.append(para(line, after=0))
    if L.get("attachments"):
        body.append(para(""))
        body.append(para(L["attachments_label"] + ":", bold=True, after=40))
        for a in L["attachments"]:
            body.append(para("• " + a, after=0))
    doc = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
           + "".join(body) + '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1300" w:right="1300" w:bottom="1300" w:left="1300" w:header="708" w:footer="708" w:gutter="0"/>'
           + ("<w:bidi/>" if rtl else "") + "</w:sectPr></w:body></w:document>")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        z.writestr("_rels/.rels", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        z.writestr("word/document.xml", doc)
    return buf.getvalue()


# ---------------------------------------------------------------- printable HTML
def _css(font_base: str) -> str:
    return f"""
@font-face{{font-family:Plex;src:url('{font_base}/IBMPlexSans.ttf')}}
@font-face{{font-family:PlexAr;src:url('{font_base}/IBMPlexSansArabic-Regular.ttf');font-weight:400}}
@font-face{{font-family:PlexAr;src:url('{font_base}/IBMPlexSansArabic-SemiBold.ttf');font-weight:600}}
@page{{size:A4;margin:18mm 17mm}}
*{{box-sizing:border-box}}
body{{font-family:Plex,PlexAr,sans-serif;color:#10183a;font-size:10.5pt;line-height:1.55;margin:0}}
[dir=rtl] body,[dir=rtl]{{font-family:PlexAr,Plex,sans-serif;line-height:1.75}}
h1{{font-size:20pt;margin:0 0 4pt;color:#0b2266;font-weight:600}} h2{{font-size:12.5pt;margin:18pt 0 6pt;color:#0b2266;font-weight:600;border-bottom:1px solid #d7deea;padding-bottom:3pt}}
.muted{{color:#5a6584}} .small{{font-size:8.8pt}}
table{{width:100%;border-collapse:collapse;margin:6pt 0}} th,td{{text-align:start;padding:4pt 6pt;border-bottom:1px solid #e2e7f0;vertical-align:top}}
th{{background:#eef2f9;font-weight:600;font-size:9pt}} td.n{{text-align:end;white-space:nowrap;font-variant-numeric:tabular-nums}}
.brand{{display:flex;justify-content:space-between;align-items:center;margin-bottom:14pt}} .brand img{{height:34pt}}
.pill{{display:inline-block;padding:0 6pt;border-radius:8pt;font-size:8pt;font-weight:600}}
.high{{background:#fde7e7;color:#9b1c1c}} .medium{{background:#fff1d6;color:#8a5300}} .low,.info{{background:#e8eefb;color:#23408e}}
.kpis{{display:grid;grid-template-columns:repeat(4,1fr);gap:8pt;margin:10pt 0}} .kpi{{border:1px solid #dbe2ee;border-radius:6pt;padding:7pt}} .kpi b{{display:block;font-size:13pt;color:#0b2266}}
.letter p{{margin:0 0 9pt}} .facts td:first-child{{width:42%;font-weight:600}} bdi{{unicode-bidi:isolate}}
.gap{{background:#fff3c4;padding:0 3pt}}
.foot{{margin-top:18pt;font-size:8pt;color:#5a6584;border-top:1px solid #e2e7f0;padding-top:6pt}}
"""


def _g(s: str) -> str:
    """Escape, then mark any [gap to fill] so it stands out."""
    s = E(s)
    import re
    return re.sub(r"(\[[^\]]+\])", r'<span class="gap">\1</span>', s)


def letter_html(L: dict, font_base="/fonts", logo=None) -> str:
    out = _letter_html(L, font_base, logo)
    return html_arabic_digits(out) if L.get("lang") == "ar" else out


def _letter_html(L: dict, font_base="/fonts", logo=None) -> str:
    d = L["dir"]
    facts = "".join(f"<tr><td>{E(k)}</td><td><bdi>{E(v)}</bdi></td></tr>" for k, v in L["facts"])
    att = "".join(f"<li><bdi>{E(a)}</bdi></li>" for a in L.get("attachments", []))
    return f"""<!doctype html><html lang="{L['lang']}" dir="{d}"><head><meta charset="utf-8"><title>{E(L['subject'])}</title><style>{_css(font_base)}</style></head>
<body><div class="letter">
<p>{'<br>'.join('<b>' + _g(s) + '</b>' if i == 0 else _g(s) for i, s in enumerate(L['sender']))}</p>
<p class="muted">{E(L['date_label'])}: {E(L['date'])}<br>{E(L['ref_label'])}: <bdi>{E(L['ref'])}</bdi></p>
<p>{'<br>'.join('<b>' + _g(s) + '</b>' if i == 0 else _g(s) for i, s in enumerate(L['recipient']))}</p>
<p><b>{E(L['subject_label'])}: <bdi>{E(L['subject'])}</bdi></b></p>
<p>{_g(L['salutation']).replace(chr(10), '<br>')}</p>
{''.join(f'<p>{_g(p)}</p>' for p in L['paragraphs'])}
{f'<table class="facts">{facts}</table>' if facts else ''}
<p>{E(L['deadline'])}</p>{f"<p>{E(L['evidence_note'])}</p>" if L.get('evidence_note') else ''}
<p>{E(L['closing'])}</p><p style="margin-top:28pt">{'<br>'.join(_g(s) for s in L['signature'])}</p>
{f"<p><b>{E(L['attachments_label'])}:</b></p><ul>{att}</ul>" if att else ''}
</div></body></html>"""


def report_html(ctx: dict, run: dict, lang: str, font_base="/fonts", logo="/img/logo.png") -> str:
    out = _report_html(ctx, run, lang, font_base, logo)
    return html_arabic_digits(out) if lang == "ar" else out


def _report_html(ctx: dict, run: dict, lang: str, font_base="/fonts", logo="/img/logo.png") -> str:
    d = "rtl" if lang == "ar" else "ltr"
    S, V, A = run["summary"], run["vat"], run["analysis"]
    rows = []
    for n, f in enumerate(run["findings"], start=1):
        ft = finding_text(f, lang)
        ev = "<br>".join(E(evidence_text(e, lang)) for e in f["evidence"][:4])
        rows.append(f"<tr><td>{n}</td><td><span class='pill {f['severity']}'>{E(ft['severity'])}</span><br><span class='small muted'>{f['risk']}/100</span></td>"
                    f"<td><b><bdi>{E(ft['title'])}</bdi></b><br>{E(ft['why'])}<br><span class='small muted'>{E(t(lang, 'rep.next_step'))}: {E(ft['step'])}</span>"
                    f"<br><span class='small muted'>{ev}</span></td><td class='n'><bdi>{E(money(f['amount_aed'], lang))}</bdi></td></tr>")
    r = V["return"]
    vat_rows = "".join(f"<tr><td>{k}</td><td>{E(t(lang, 'box.' + k))}</td><td class='n'>{E(money(r[k]['amount'], lang)) if 'amount' in r[k] else ''}</td>"
                       f"<td class='n'>{E(money(r[k]['vat'], lang))}</td></tr>" for k in ("1a", "1b", "1c", "1d", "3", "4", "5", "8", "9", "10", "11", "12", "13", "14")
                       if k in r and (k in ("8", "11", "12", "13", "14") or Decimal(r[k].get("vat", "0")) or Decimal(r[k].get("amount", "0") or "0")))
    checks = "".join(f"<li>{'✓' if c['ok'] else '✗'} {E(t(lang, c['code']))}</li>" for c in run.get("checks", []))
    c = A.get("cash", {})
    fc = A.get("forecast") or {}
    gen = date.today().isoformat()
    return f"""<!doctype html><html lang="{lang}" dir="{d}"><head><meta charset="utf-8"><title>{E(t(lang, 'rep.title'))}</title><style>{_css(font_base)}</style></head><body>
<div class="brand"><div><h1>{E(t(lang, 'rep.title'))}</h1><div class="muted"><bdi>{E(ctx.get('client_name') or '')}</bdi> · <bdi>{E(ctx.get('name') or '')}</bdi> · {E(fdate(ctx.get('period_start'), lang) or '')} – {E(fdate(ctx.get('period_end'), lang) or '')}</div></div><img src="{logo}" alt="Dirhami"></div>
<div class="kpis"><div class="kpi">{E(t(lang, 'rep.findings'))}<b>{S['findings']}</b><span class="small muted">{S['high']} {E(t(lang, 'sev.high'))} · {S['medium']} {E(t(lang, 'sev.medium'))}</span></div>
<div class="kpi">{E(t(lang, 'rep.at_stake'))}<b><bdi>{E(money(S['at_stake'], lang))}</bdi></b></div>
<div class="kpi">{E(t(lang, 'rep.recoverable'))}<b><bdi>{E(money(S['recoverable'], lang))}</bdi></b></div>
<div class="kpi">{E(t(lang, 'rep.vat_payable'))}<b><bdi>{E(money(S['vat_payable'] or '0', lang))}</bdi></b></div></div>
<h2>{E(t(lang, 'rep.scope'))}</h2><p>{E(t(lang, 'rep.scope_text', docs=S['documents'], records=S['records']))}</p>
<h2>{E(t(lang, 'rep.findings'))}</h2><table><tr><th>#</th><th>{E(t(lang, 'rep.severity'))}</th><th>{E(t(lang, 'rep.finding'))}</th><th>{E(t(lang, 'rep.amount_aed'))}</th></tr>{''.join(rows)}</table>
<h2>{E(t(lang, 'rep.cash'))}</h2><table><tr><td>{E(t(lang, 'rep.opening'))}</td><td class="n"><bdi>{E(money(c.get('opening'), lang))}</bdi></td><td>{E(t(lang, 'rep.closing'))}</td><td class="n"><bdi>{E(money(c.get('closing'), lang))}</bdi></td></tr>
<tr><td>{E(t(lang, 'rep.inflow'))}</td><td class="n"><bdi>{E(money(c.get('inflow'), lang))}</bdi></td><td>{E(t(lang, 'rep.outflow'))}</td><td class="n"><bdi>{E(money(c.get('outflow'), lang))}</bdi></td></tr>
{f"<tr><td>{E(t(lang, 'rep.forecast30'))}</td><td class='n'><bdi>{E(money(fc.get('ending_cash'), lang))}</bdi></td><td colspan='2' class='small muted'>{E(t(lang, 'rep.forecast_note'))}</td></tr>" if fc else ''}</table>
<h2>{E(t(lang, 'rep.vat201'))}</h2><table><tr><th>{E(t(lang, 'rep.box'))}</th><th>{E(t(lang, 'rep.description'))}</th><th>{E(t(lang, 'rep.amount_aed'))}</th><th>{E(t(lang, 'rep.vat_aed'))}</th></tr>{vat_rows}</table>
<p class="small muted">{E(t(lang, 'rep.draft_note'))}</p>
<h2>{E(t(lang, 'rep.checks'))}</h2><ul>{checks}</ul>
<h2>{E(t(lang, 'rep.limits'))}</h2><p class="small">{E(t(lang, 'rep.limits_text'))}</p>
<div class="foot">{E(t(lang, 'rep.footer', date=gen))}</div></body></html>"""


def pdf_from_html(doc: str) -> bytes | None:
    """Render with headless Chromium when it is installed (correct Arabic shaping).
    Returns None when no browser is available; the app then offers the print view."""
    exe = os.environ.get("DIRHAMI_CHROMIUM") or ""
    if os.environ.get("DIRHAMI_PDF", "").lower() in ("0", "off", "no") or (exe and not os.path.exists(exe)):
        return None
    try:
        from playwright.sync_api import sync_playwright
    except Exception:  # noqa: BLE001
        return None
    import tempfile
    base = "file://" + WEB
    doc = doc.replace("url('/fonts/", f"url('{base}/fonts/").replace('src="/img/', f'src="{base}/img/')
    tmp = None
    try:
        # Loaded from a file so that the bundled Arabic font and the logo can be read.
        with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as f:
            f.write(doc)
            tmp = f.name
        with sync_playwright() as p:
            exe = os.environ.get("DIRHAMI_CHROMIUM")
            b = p.chromium.launch(executable_path=exe) if exe else p.chromium.launch()
            page = b.new_page()
            page.goto("file://" + tmp, wait_until="load")
            page.evaluate("document.fonts.ready")
            page.wait_for_timeout(100)
            pdf = page.pdf(format="A4", print_background=True, margin={"top": "16mm", "bottom": "16mm", "left": "15mm", "right": "15mm"})
            b.close()
            return pdf
    except Exception:  # noqa: BLE001
        return None
    finally:
        if tmp:
            os.unlink(tmp)
