"""Evidence-driven correspondence: claim, refund, enquiry and clarification letters
built only from a finding's verified facts, in English, Arabic and French.

A letter never contains a number, reference, date or party that is not in the records.
Anything the records do not hold (such as the recipient's address) is left as a marked
gap for the user to fill, and nothing is ever sent without a person approving it.
The figures are formatted per language but are the same values in every language.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from .money import fmt

MONTHS = {
    "en": ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"],
    "fr": ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"],
    "ar": ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"],
}
AND = {"en": " and ", "fr": " et ", "ar": " و"}


def fdate(s, lang):
    if not s:
        return None
    d = date.fromisoformat(s) if isinstance(s, str) else s
    return f"{d.day} {MONTHS[lang][d.month - 1]} {d.year}"


def flist(items, lang, conv=lambda x: x):
    items = [conv(i) for i in items if i]
    if not items:
        return None
    if len(items) == 1:
        return items[0]
    return ", ".join(items[:-1]) + AND[lang] + items[-1]


# Which letter fits which finding. The agent proposes it; the user decides.
FOR_FINDING = {
    "underpayment": "underpayment_recovery",
    "overdue_receivable": "outstanding_payment_claim",
    "duplicate_payment": "duplicate_payment_refund",
    "supplier_overpayment": "overcharge_dispute",
    "missing_payout": "missing_transaction_enquiry",
    "vat_invalid_invoice": "vat_discrepancy_clarification",
    "vat_invoice_not_titled": "vat_discrepancy_clarification",
    "vat_undercharged": "vat_discrepancy_clarification",
    "vat_overcharged": "vat_discrepancy_clarification",
    "vat_charged_on_zero_rated": "vat_discrepancy_clarification",
    "vat_supplier_amount": "invoice_discrepancy_notification",
    "customer_overpayment": "customer_account_reconciliation",
}

L = {
    "en": {
        "our_ref": "Our reference", "date": "Date", "subject": "Subject", "to": "To", "attachments": "Enclosures",
        "salutation": "Dear Sir or Madam,", "closing": "Yours faithfully,", "details": "Details",
        "deadline": "We would be grateful for your response within 14 days of the date of this letter.",
        "evidence_note": "Copies of the supporting records are enclosed.",
        "gap_address": "[Recipient's address]", "gap_signatory": "[Name and title of signatory]",
        "f": {"invoice_no": "Invoice number", "invoice_date": "Invoice date", "due_date": "Due date", "expected": "Invoice amount",
              "invoice_amount": "Invoice amount", "received": "Amount received", "paid": "Total paid", "difference": "Amount in question",
              "payment_refs": "Payment references", "payment_dates": "Payment dates", "payout_id": "Payout ID", "payout_date": "Payout date",
              "net": "Net amount", "gross": "Gross amount", "fees": "Fees", "vat_stated": "VAT shown on invoice", "expected_vat": "VAT due at 5%",
              "taxable": "Taxable amount", "original": "Original amount"},
    },
    "fr": {
        "our_ref": "Notre référence", "date": "Date", "subject": "Objet", "to": "Destinataire", "attachments": "Pièces jointes",
        "salutation": "Madame, Monsieur,", "closing": "Nous vous prions d'agréer, Madame, Monsieur, l'expression de nos salutations distinguées.",
        "details": "Détails", "deadline": "Nous vous serions reconnaissants de nous répondre dans un délai de 14 jours à compter de la date de la présente.",
        "evidence_note": "Vous trouverez ci-joint copie des pièces justificatives.",
        "gap_address": "[Adresse du destinataire]", "gap_signatory": "[Nom et fonction du signataire]",
        "f": {"invoice_no": "Numéro de facture", "invoice_date": "Date de facture", "due_date": "Date d'échéance", "expected": "Montant de la facture",
              "invoice_amount": "Montant de la facture", "received": "Montant reçu", "paid": "Total payé", "difference": "Montant concerné",
              "payment_refs": "Références de paiement", "payment_dates": "Dates de paiement", "payout_id": "Identifiant du versement",
              "payout_date": "Date du versement", "net": "Montant net", "gross": "Montant brut", "fees": "Frais", "vat_stated": "TVA indiquée sur la facture",
              "expected_vat": "TVA due à 5 %", "taxable": "Montant imposable", "original": "Montant d'origine"},
    },
    "ar": {
        "our_ref": "مرجعنا", "date": "التاريخ", "subject": "الموضوع", "to": "إلى", "attachments": "المرفقات",
        "salutation": "السادة المحترمون،\nتحية طيبة وبعد،", "closing": "وتفضلوا بقبول فائق الاحترام والتقدير،", "details": "التفاصيل",
        "deadline": "نرجو التكرم بالرد خلال أربعة عشر (14) يوماً من تاريخ هذا الخطاب.",
        "evidence_note": "مرفق طيه نسخ من المستندات المؤيدة.",
        "gap_address": "[عنوان المرسل إليه]", "gap_signatory": "[اسم المفوّض بالتوقيع وصفته]",
        "f": {"invoice_no": "رقم الفاتورة", "invoice_date": "تاريخ الفاتورة", "due_date": "تاريخ الاستحقاق", "expected": "قيمة الفاتورة",
              "invoice_amount": "قيمة الفاتورة", "received": "المبلغ المستلم", "paid": "إجمالي المبلغ المدفوع", "difference": "المبلغ محل المطالبة",
              "payment_refs": "مراجع الدفع", "payment_dates": "تواريخ الدفع", "payout_id": "رقم التسوية", "payout_date": "تاريخ التسوية",
              "net": "المبلغ الصافي", "gross": "المبلغ الإجمالي", "fees": "الرسوم", "vat_stated": "ضريبة القيمة المضافة المبيّنة في الفاتورة",
              "expected_vat": "الضريبة المستحقة بنسبة 5%", "taxable": "المبلغ الخاضع للضريبة", "original": "المبلغ الأصلي"},
    },
}

# Letter bodies. {placeholders} are filled only from verified facts.
T = {
    "underpayment_recovery": {
        "en": ("Outstanding balance on invoice {invoice_no}",
               ["We refer to our tax invoice {invoice_no} dated {invoice_date} for {expected}.",
                "Our bank records show that we received {received} on {payment_dates} (reference {payment_refs}), which leaves a balance of {difference} unpaid against this invoice.",
                "We would be grateful if you could arrange payment of the outstanding {difference}. If you consider that the balance is not due, please let us know the reason together with any supporting documents, so that we can review it with you."],
               ["invoice_no", "invoice_date", "expected", "received", "difference", "payment_refs", "payment_dates"]),
        "fr": ("Solde restant dû sur la facture {invoice_no}",
               ["Nous nous référons à notre facture {invoice_no} du {invoice_date} d'un montant de {expected}.",
                "Nos relevés bancaires indiquent la réception de {received} le {payment_dates} (référence {payment_refs}), ce qui laisse un solde impayé de {difference} au titre de cette facture.",
                "Nous vous serions obligés de bien vouloir procéder au règlement du solde de {difference}. Si vous estimez que ce solde n'est pas dû, merci de nous en indiquer le motif, accompagné de tout justificatif, afin que nous puissions l'examiner ensemble."],
               ["invoice_no", "invoice_date", "expected", "received", "difference", "payment_refs", "payment_dates"]),
        "ar": ("رصيد مستحق على الفاتورة رقم {invoice_no}",
               ["بالإشارة إلى فاتورتنا الضريبية رقم {invoice_no} المؤرخة في {invoice_date} بقيمة {expected}،",
                "تُظهر سجلاتنا البنكية استلام مبلغ {received} بتاريخ {payment_dates} (المرجع {payment_refs})، وبذلك يتبقى رصيد غير مسدد قدره {difference} على هذه الفاتورة.",
                "نرجو التكرم بالعمل على سداد الرصيد المتبقي البالغ {difference}. وفي حال رأيتم أن هذا الرصيد غير مستحق، نرجو إفادتنا بالسبب مع أي مستندات مؤيدة، لنتمكن من مراجعته معكم."],
               ["invoice_no", "invoice_date", "expected", "received", "difference", "payment_refs", "payment_dates"]),
    },
    "outstanding_payment_claim": {
        "en": ("Payment overdue on invoice {invoice_no}",
               ["We refer to our tax invoice {invoice_no} dated {invoice_date} for {expected}, which fell due for payment on {due_date}.",
                "As at {period_end}, we have not received any payment against this invoice.",
                "We would be grateful if you could arrange payment of {expected}. If payment has already been made, please send us the payment date and reference so that we can match it to our records."],
               ["invoice_no", "invoice_date", "due_date", "expected"]),
        "fr": ("Retard de paiement de la facture {invoice_no}",
               ["Nous nous référons à notre facture {invoice_no} du {invoice_date} d'un montant de {expected}, arrivée à échéance le {due_date}.",
                "À la date du {period_end}, nous n'avons reçu aucun paiement au titre de cette facture.",
                "Nous vous serions reconnaissants de bien vouloir procéder au règlement de {expected}. Si le paiement a déjà été effectué, merci de nous communiquer sa date et sa référence afin que nous puissions le rapprocher de nos écritures."],
               ["invoice_no", "invoice_date", "due_date", "expected"]),
        "ar": ("تأخر سداد الفاتورة رقم {invoice_no}",
               ["بالإشارة إلى فاتورتنا الضريبية رقم {invoice_no} المؤرخة في {invoice_date} بقيمة {expected}، والتي استحق سدادها بتاريخ {due_date}،",
                "نود إفادتكم بأنه حتى تاريخ {period_end} لم نستلم أي دفعة مقابل هذه الفاتورة.",
                "نرجو التكرم بسداد مبلغ {expected}. وفي حال تم السداد بالفعل، نرجو تزويدنا بتاريخ الدفع ومرجعه لمطابقته مع سجلاتنا."],
               ["invoice_no", "invoice_date", "due_date", "expected"]),
    },
    "duplicate_payment_refund": {
        "en": ("Duplicate payment of invoice {invoice_no}",
               ["We refer to your invoice {invoice_no} dated {invoice_date} for {invoice_amount}.",
                "Our bank records show that this invoice was paid {payments} from our account, on {payment_dates} (references {payment_refs}), a total of {paid}. As the invoice was payable once, {difference} was paid in error.",
                "We would be grateful if you could refund {difference} to our account, or confirm in writing that this amount will be credited against your next invoice to us."],
               ["invoice_no", "invoice_date", "invoice_amount", "paid", "difference", "payment_refs", "payment_dates"]),
        "fr": ("Double paiement de la facture {invoice_no}",
               ["Nous nous référons à votre facture {invoice_no} du {invoice_date} d'un montant de {invoice_amount}.",
                "Nos relevés bancaires indiquent que cette facture a été réglée {payments} depuis notre compte, le {payment_dates} (références {payment_refs}), soit un total de {paid}. La facture n'étant due qu'une seule fois, un montant de {difference} a été versé par erreur.",
                "Nous vous serions obligés de bien vouloir nous rembourser {difference}, ou de nous confirmer par écrit que ce montant sera imputé en avoir sur votre prochaine facture."],
               ["invoice_no", "invoice_date", "invoice_amount", "paid", "difference", "payment_refs", "payment_dates"]),
        "ar": ("دفع مكرر للفاتورة رقم {invoice_no}",
               ["بالإشارة إلى فاتورتكم رقم {invoice_no} المؤرخة في {invoice_date} بقيمة {invoice_amount}،",
                "تُظهر سجلاتنا البنكية أن هذه الفاتورة قد سُددت {payments} من حسابنا بتاريخ {payment_dates} (المراجع {payment_refs})، بإجمالي {paid}. وحيث إن الفاتورة مستحقة السداد مرة واحدة فقط، فقد تم دفع مبلغ {difference} عن طريق الخطأ.",
                "نرجو التكرم بإعادة مبلغ {difference} إلى حسابنا، أو تأكيد خصم هذا المبلغ كتابياً من فاتورتكم القادمة لنا."],
               ["invoice_no", "invoice_date", "invoice_amount", "paid", "difference", "payment_refs", "payment_dates"]),
    },
    "overcharge_dispute": {
        "en": ("Payment above the amount of invoice {invoice_no}",
               ["We refer to your invoice {invoice_no} dated {invoice_date} for {invoice_amount}.",
                "Our records show payments totalling {paid} against this invoice, which is {difference} more than the amount invoiced.",
                "Please refund the excess of {difference}, or confirm that it will be credited against your next invoice. If you believe the additional amount is due, please send us the supporting invoice."],
               ["invoice_no", "invoice_date", "invoice_amount", "paid", "difference", "payment_refs"]),
        "fr": ("Paiement supérieur au montant de la facture {invoice_no}",
               ["Nous nous référons à votre facture {invoice_no} du {invoice_date} d'un montant de {invoice_amount}.",
                "Nos écritures font apparaître des paiements d'un total de {paid} au titre de cette facture, soit {difference} de plus que le montant facturé.",
                "Merci de bien vouloir nous rembourser l'excédent de {difference}, ou de nous confirmer qu'il sera imputé sur votre prochaine facture. Si vous estimez ce montant dû, merci de nous transmettre la facture correspondante."],
               ["invoice_no", "invoice_date", "invoice_amount", "paid", "difference", "payment_refs"]),
        "ar": ("دفع يتجاوز قيمة الفاتورة رقم {invoice_no}",
               ["بالإشارة إلى فاتورتكم رقم {invoice_no} المؤرخة في {invoice_date} بقيمة {invoice_amount}،",
                "تُظهر سجلاتنا دفعات بإجمالي {paid} مقابل هذه الفاتورة، أي بزيادة قدرها {difference} عن القيمة المفوترة.",
                "نرجو التكرم بإعادة المبلغ الزائد البالغ {difference}، أو تأكيد خصمه من فاتورتكم القادمة. وفي حال رأيتم أن المبلغ الإضافي مستحق، نرجو تزويدنا بالفاتورة المؤيدة."],
               ["invoice_no", "invoice_date", "invoice_amount", "paid", "difference", "payment_refs"]),
    },
    "missing_transaction_enquiry": {
        "en": ("Settlement {payout_id} not received",
               ["Your settlement report shows payout {payout_id} dated {payout_date}, with a net amount of {net} (gross {gross}, less fees of {fees}).",
                "We have not found this amount in our bank statement for the period ending {period_end}.",
                "Please confirm the status of this payout, the date and bank reference of the transfer, and the account to which it was sent."],
               ["payout_id", "payout_date", "net", "gross", "fees"]),
        "fr": ("Versement {payout_id} non reçu",
               ["Votre rapport de règlement fait état du versement {payout_id} du {payout_date}, d'un montant net de {net} (brut {gross}, déduction faite de frais de {fees}).",
                "Nous ne retrouvons pas ce montant sur notre relevé bancaire pour la période se terminant le {period_end}.",
                "Merci de nous confirmer le statut de ce versement, la date et la référence bancaire du virement, ainsi que le compte sur lequel il a été effectué."],
               ["payout_id", "payout_date", "net", "gross", "fees"]),
        "ar": ("عدم استلام التسوية رقم {payout_id}",
               ["يُظهر تقرير التسويات الصادر عنكم التسوية رقم {payout_id} بتاريخ {payout_date}، بمبلغ صافٍ قدره {net} (إجمالي {gross} مخصوماً منه رسوم بقيمة {fees}).",
                "لم نجد هذا المبلغ في كشف حسابنا البنكي للفترة المنتهية في {period_end}.",
                "نرجو التكرم بتأكيد حالة هذه التسوية، وتزويدنا بتاريخ التحويل ومرجعه البنكي والحساب الذي حُوّل إليه المبلغ."],
               ["payout_id", "payout_date", "net", "gross", "fees"]),
    },
    "vat_discrepancy_clarification:vat_invalid_invoice": {
        "en": ("Tax invoice {invoice_no}: supplier TRN missing",
               ["We have received your invoice {invoice_no} dated {invoice_date}, on which VAT of {vat_stated} is charged on a taxable amount of {taxable}.",
                "The invoice does not show your Tax Registration Number (TRN). Under the UAE VAT rules, a tax invoice must show the supplier's TRN, and we are unable to recover the VAT charged without a valid tax invoice.",
                "Please send us a corrected tax invoice showing your TRN. If you are not registered for VAT, please confirm this in writing, as VAT should not then have been charged."],
               ["invoice_no", "invoice_date", "taxable", "vat_stated"]),
        "fr": ("Facture {invoice_no} : numéro d'enregistrement fiscal (TRN) manquant",
               ["Nous avons bien reçu votre facture {invoice_no} du {invoice_date}, sur laquelle une TVA de {vat_stated} est appliquée à un montant imposable de {taxable}.",
                "Cette facture ne mentionne pas votre numéro d'enregistrement fiscal (TRN). Selon la réglementation émiratie en matière de TVA, une facture fiscale doit indiquer le TRN du fournisseur, et nous ne pouvons pas récupérer la TVA facturée sans une facture fiscale valable.",
                "Merci de nous adresser une facture rectifiée mentionnant votre TRN. Si vous n'êtes pas enregistré à la TVA, merci de nous le confirmer par écrit, la TVA n'ayant alors pas lieu d'être facturée."],
               ["invoice_no", "invoice_date", "taxable", "vat_stated"]),
        "ar": ("الفاتورة الضريبية رقم {invoice_no}: عدم ذكر رقم التسجيل الضريبي للمورد",
               ["استلمنا فاتورتكم رقم {invoice_no} المؤرخة في {invoice_date}، والتي احتُسبت فيها ضريبة القيمة المضافة بمبلغ {vat_stated} على مبلغ خاضع للضريبة قدره {taxable}.",
                "لا تتضمن الفاتورة رقم التسجيل الضريبي الخاص بكم. ووفقاً لأحكام ضريبة القيمة المضافة في دولة الإمارات، يجب أن تتضمن الفاتورة الضريبية رقم التسجيل الضريبي للمورد، ولا يمكننا استرداد الضريبة المحتسبة دون فاتورة ضريبية صحيحة.",
                "نرجو التكرم بتزويدنا بفاتورة ضريبية مصححة تتضمن رقم التسجيل الضريبي. وفي حال عدم تسجيلكم لأغراض ضريبة القيمة المضافة، نرجو تأكيد ذلك كتابياً، إذ لا يجوز عندئذٍ احتساب الضريبة."],
               ["invoice_no", "invoice_date", "taxable", "vat_stated"]),
    },
    "vat_discrepancy_clarification:vat_undercharged": {
        "en": ("Invoice {invoice_no}: correction of the VAT amount",
               ["Our tax invoice {invoice_no} dated {invoice_date} showed VAT of {vat_stated} on a taxable amount of {taxable}.",
                "VAT at the standard rate of 5% on this amount is {expected_vat}, so the VAT shown on the invoice was {difference} lower than it should have been. We are required to account for the correct amount of VAT.",
                "We will issue a corrected tax invoice for the additional VAT of {difference} and would be grateful if you could settle this amount on receipt. We apologise for any inconvenience."],
               ["invoice_no", "invoice_date", "taxable", "vat_stated", "expected_vat", "difference"]),
        "fr": ("Facture {invoice_no} : rectification du montant de TVA",
               ["Notre facture {invoice_no} du {invoice_date} faisait apparaître une TVA de {vat_stated} sur un montant imposable de {taxable}.",
                "La TVA au taux normal de 5 % sur ce montant s'élève à {expected_vat} ; la TVA indiquée était donc inférieure de {difference} au montant exact. Nous sommes tenus de déclarer le montant correct de la TVA.",
                "Nous vous adresserons une facture rectificative pour le complément de TVA de {difference} et vous serions reconnaissants de bien vouloir le régler à réception. Nous vous prions de nous excuser pour ce désagrément."],
               ["invoice_no", "invoice_date", "taxable", "vat_stated", "expected_vat", "difference"]),
        "ar": ("الفاتورة رقم {invoice_no}: تصحيح مبلغ ضريبة القيمة المضافة",
               ["تضمنت فاتورتنا الضريبية رقم {invoice_no} المؤرخة في {invoice_date} ضريبة قيمة مضافة بمبلغ {vat_stated} على مبلغ خاضع للضريبة قدره {taxable}.",
                "تبلغ الضريبة بالنسبة الأساسية 5% على هذا المبلغ {expected_vat}، أي أن الضريبة المبيّنة في الفاتورة تقل بمبلغ {difference} عن المبلغ الصحيح، ونحن ملزمون باحتساب الضريبة بمبلغها الصحيح.",
                "سنصدر فاتورة ضريبية مصححة بقيمة الضريبة الإضافية البالغة {difference}، ونرجو التكرم بسدادها عند الاستلام. مع اعتذارنا عن أي إزعاج."],
               ["invoice_no", "invoice_date", "taxable", "vat_stated", "expected_vat", "difference"]),
    },
    "customer_account_reconciliation": {
        "en": ("Reconciliation of your account: invoice {invoice_no}",
               ["We refer to our tax invoice {invoice_no} dated {invoice_date} for {expected}.",
                "We have received {received} against this invoice, which is {difference} more than the amount invoiced.",
                "Please let us know whether you would like this amount refunded or held as a credit against future invoices."],
               ["invoice_no", "invoice_date", "expected", "received", "difference"]),
        "fr": ("Rapprochement de votre compte : facture {invoice_no}",
               ["Nous nous référons à notre facture {invoice_no} du {invoice_date} d'un montant de {expected}.",
                "Nous avons reçu {received} au titre de cette facture, soit {difference} de plus que le montant facturé.",
                "Merci de nous indiquer si vous souhaitez le remboursement de ce montant ou son imputation en avoir sur vos prochaines factures."],
               ["invoice_no", "invoice_date", "expected", "received", "difference"]),
        "ar": ("مطابقة حسابكم: الفاتورة رقم {invoice_no}",
               ["بالإشارة إلى فاتورتنا الضريبية رقم {invoice_no} المؤرخة في {invoice_date} بقيمة {expected}،",
                "استلمنا مبلغ {received} مقابل هذه الفاتورة، أي بزيادة قدرها {difference} عن القيمة المفوترة.",
                "نرجو إفادتنا بما إذا كنتم ترغبون في استرداد هذا المبلغ أو الاحتفاظ به رصيداً دائناً لفواتير لاحقة."],
               ["invoice_no", "invoice_date", "expected", "received", "difference"]),
    },
}
T["vat_discrepancy_clarification:vat_invoice_not_titled"] = T["vat_discrepancy_clarification:vat_invalid_invoice"]
T["invoice_discrepancy_notification"] = T["vat_discrepancy_clarification:vat_undercharged"]


TIMES = {"en": {2: "twice", 3: "three times", 4: "four times"}, "fr": {2: "à deux reprises", 3: "à trois reprises", 4: "à quatre reprises"},
         "ar": {2: "مرتين", 3: "ثلاث مرات", 4: "أربع مرات"}}


def _times(n, lang):
    if not n:
        return None
    return TIMES[lang].get(int(n)) or {"en": f"{n} times", "fr": f"{n} fois", "ar": f"{n} مرات"}[lang]


def _template(letter_type, finding_type):
    return T.get(f"{letter_type}:{finding_type}") or T.get(letter_type)


def _values(f: dict, lang: str) -> dict:
    x = f["facts"]
    money = lambda k: fmt(Decimal(x[k]), "AED", lang) if x.get(k) not in (None, "") else None  # noqa: E731
    v = {
        "invoice_no": x.get("invoice_no"), "payout_id": x.get("payout_id"),
        "invoice_date": fdate(x.get("invoice_date"), lang), "due_date": fdate(x.get("due_date"), lang),
        "payout_date": fdate(x.get("payout_date"), lang), "period_end": fdate(x.get("period_end"), lang),
        "expected": money("expected"), "received": money("received"), "difference": money("difference"),
        "invoice_amount": money("invoice_amount"), "paid": money("paid"), "net": money("net"), "gross": money("gross"), "fees": money("fees"),
        "payments": _times(x.get("payments"), lang),
        "payment_refs": flist(x.get("payment_refs") or [], lang), "payment_dates": flist(x.get("payment_dates") or [], lang, lambda d: fdate(d, lang)),
        "vat_stated": money("vat_stated") or money("stated"), "taxable": money("net"),
        "expected_vat": money("expected") if f["type"].startswith("vat_") else None,
    }
    if f["type"].startswith("vat_"):
        v["difference"] = money("difference") or (fmt(Decimal(f["amount_aed"]), "AED", lang))
        v["expected_vat"] = money("expected") or money("vat_due")
    return v


def draft(finding: dict, lang: str, org: dict, engagement_ref: str, signatory: str | None = None, today: date | None = None) -> dict:
    """Build a letter as structured content. Returns {'error': ...} when the facts
    needed for the letter are not in the records, rather than writing around them."""
    lt = finding.get("letter") or FOR_FINDING.get(finding["type"])
    tpl = _template(lt, finding["type"]) if lt else None
    if not tpl:
        return {"error": "no_letter_for_finding"}
    subject, paras, needed = tpl[lang]
    vals = _values(finding, lang)
    missing = [k for k in needed if not vals.get(k)]
    if missing:
        return {"error": "facts_missing", "missing": missing}
    if "{period_end}" in " ".join(paras) and not vals.get("period_end"):
        return {"error": "facts_missing", "missing": ["period_end"]}
    lab = L[lang]
    facts_rows = []
    for k in ("invoice_no", "payout_id", "invoice_date", "payout_date", "due_date", "taxable", "invoice_amount", "expected", "gross", "fees", "net",
              "vat_stated", "expected_vat", "received", "paid", "payment_dates", "payment_refs", "difference"):
        if k in needed and vals.get(k):
            facts_rows.append([lab["f"].get(k, k), vals[k]])
    gaps = []
    recipient = finding.get("counterparty") or finding["facts"].get("party") or ""
    if not recipient or recipient == "payment provider":
        recipient_label = {"en": "[Payment provider name]", "fr": "[Nom du prestataire de paiement]", "ar": "[اسم مزود خدمة الدفع]"}[lang]
        gaps.append("recipient")
    else:
        recipient_label = recipient
    gaps.append("recipient_address")
    sender = [org.get("name") or "", org.get("address") or "", (f"TRN: {org['trn']}" if lang != "ar" else f"رقم التسجيل الضريبي: {org['trn']}") if org.get("trn") else "", org.get("email") or ""]
    if not org.get("name"):
        gaps.append("sender_name")
    attachments = []
    for e in finding.get("evidence", []):
        if e.get("reference") and e.get("doc_name"):
            attachments.append(f"{e['doc_name']} ({e['reference']})")
        elif e.get("doc_name"):
            attachments.append(e["doc_name"])
    attachments = list(dict.fromkeys(attachments))
    today = today or date.today()
    import re as _re
    iso = (lambda v: f"\u2068{v}\u2069" if _re.search(r"[A-Za-z]", str(v)) else v) if lang == "ar" else (lambda v: v)
    body = [p.format(**{k: iso(v or "") for k, v in vals.items()}) for p in paras]
    if lang == "ar":  # Arabic letters use Arabic-Indic digits; codes with Latin letters stay as written
        from .i18n import arabic_digits as ad
        body = [ad(p) for p in body]
        facts_rows = [[ad(str(a)), ad(str(b))] for a, b in facts_rows]
    out = {
        "type": lt, "finding": finding["id"], "lang": lang, "dir": "rtl" if lang == "ar" else "ltr",
        "sender": [s for s in sender if s], "recipient": [recipient_label, lab["gap_address"]],
        "date_label": lab["date"], "date": fdate(today.isoformat(), lang), "ref_label": lab["our_ref"], "ref": f"{engagement_ref}/{finding['id'][-6:].upper()}",
        "subject_label": lab["subject"], "subject": subject.format(**{k: iso(v or "") for k, v in vals.items()}),
        "salutation": lab["salutation"], "paragraphs": body, "details_label": lab["details"], "facts": facts_rows,
        "deadline": lab["deadline"], "evidence_note": lab["evidence_note"] if attachments else "",
        "attachments_label": lab["attachments"], "attachments": attachments, "closing": lab["closing"],
        "signature": [signatory or lab["gap_signatory"], org.get("name") or ""],
        "gaps": gaps + ([] if signatory else ["signatory"]), "status": "draft",
        "amounts_used": {k: finding["facts"].get(k) for k in ("expected", "received", "difference", "invoice_amount", "paid", "net", "gross", "fees", "vat_stated") if finding["facts"].get(k) is not None},
    }
    if lang == "ar":
        from .i18n import arabic_digits as ad
        out["date"], out["subject"], out["deadline"] = ad(out["date"]), ad(out["subject"]), ad(out["deadline"])
    return out
