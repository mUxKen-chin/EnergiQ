"""LESCO/FESCO bill PDF extraction and validation (pdfplumber).

Retrieval from the PITC portal (with the user typing its picture code) lives in
``portal_sessions.py``. Both that path and manual upload produce PDF bytes that go through
``extract_bill`` - one extraction, validation and normalisation pipeline.

Extraction strategy
-------------------
The upper half of PITC bills mixes Urdu and English and pdfplumber returns parts of it in
scrambled, right-to-left order. The lower "bank stamp" section and the payment-code line
(``https://efan.gov.pk/ OCT 26 - ... - 000013139 - 12 NOV 26 - 000013661 - ...``) are laid
out left-to-right and are reliable, so they are the primary sources. Every value that is
printed in more than one place is cross-checked; if the copies disagree the bill is rejected
instead of storing a possibly wrong number.
"""
from __future__ import annotations

import io
import logging
import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

import pdfplumber

from ..constants import PROVIDERS

log = logging.getLogger('energiq.bills')

MONTHS = {m: i for i, m in enumerate(
    ['JAN', 'FEB', 'MAR', 'APR', 'MAY', 'JUN', 'JUL', 'AUG', 'SEP', 'OCT', 'NOV', 'DEC'], start=1)}
MON = r'(JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)'
NUM = r'(\d[\d,]*)'

MAX_AMOUNT = Decimal('5000000')   # PKR; anything above is treated as an extraction error
MAX_UNITS = 500000


class ExtractionError(Exception):
    """The PDF could not be read or failed validation. ``message`` is safe to show to users."""

    def __init__(self, message: str, code: str = 'EXTRACTION_FAILED'):
        super().__init__(message)
        self.message = message
        self.code = code


CAPTCHA_MESSAGE = ('The {provider} bill portal now asks for a CAPTCHA (a picture code that must be typed by a person), '
                   'so EnergiQ cannot retrieve the bill automatically. Download the bill from bill.pitc.com.pk and use '
                   'Upload PDF instead.')


class ProviderError(Exception):
    """Automatic retrieval failed. ``message`` is safe to show to users."""

    def __init__(self, message: str, code: str = 'PORTAL_ERROR', retryable: bool = False):
        super().__init__(message)
        self.message = message
        self.code = code
        self.retryable = retryable


@dataclass
class ExtractedBill:
    provider: str
    customer_id: str
    billing_month: date
    units_consumed: int
    payable_amount: Decimal
    current_bill_amount: Decimal | None = None
    amount_after_due: Decimal | None = None
    due_date: date | None = None
    history: list[dict] = field(default_factory=list)


# --------------------------------------------------------------------------- helpers

def _month(mon: str, yy: str) -> date:
    year = int(yy)
    year = year + 2000 if year < 100 else year
    return date(year, MONTHS[mon.upper()], 1)


def _day(dd: str, mon: str, yy: str) -> date | None:
    try:
        year = int(yy)
        return date(year + 2000 if year < 100 else year, MONTHS[mon.upper()], int(dd))
    except ValueError:
        return None


def _amount(raw: str | None) -> Decimal | None:
    if raw is None:
        return None
    value = Decimal(raw.replace(',', ''))
    return value


def _months_between(a: date, b: date) -> int:
    return (b.year - a.year) * 12 + (b.month - a.month)


def pdf_text(pdf_bytes: bytes) -> str:
    if not pdf_bytes or not pdf_bytes.startswith(b'%PDF-'):
        raise ExtractionError('The file is not a valid PDF document.', 'INVALID_PDF')
    try:
        with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
            if not pdf.pages:
                raise ExtractionError('The PDF has no pages.', 'INVALID_PDF')
            text = '\n'.join(page.extract_text() or '' for page in pdf.pages)
    except ExtractionError:
        raise
    except Exception as exc:  # pdfminer raises many different exception types for damaged files
        log.warning('PDF parsing failed: %s', type(exc).__name__)
        raise ExtractionError('The PDF is damaged or could not be read.', 'INVALID_PDF')
    if not text.strip():
        raise ExtractionError(
            'The PDF contains no selectable text (it may be a scanned image). '
            'Upload the bill downloaded from the PITC website.', 'NO_TEXT')
    return text


def _agree(label: str, *values):
    present = [v for v in values if v is not None]
    if len(set(present)) > 1:
        raise ExtractionError(
            f'The {label} printed on this bill could not be read consistently, so it was not saved. '
            'Please upload the original PDF from the PITC website.', 'INCONSISTENT')
    return present[0] if present else None


# --------------------------------------------------------------------------- extraction

def extract_bill(pdf_bytes: bytes, provider: str, expected_customer_id: str) -> ExtractedBill:
    provider = provider.upper()
    text = pdf_text(pdf_bytes)
    upper = text.upper()

    # Provider -----------------------------------------------------------------
    detected = [code for code, cfg in PROVIDERS.items() if any(m in upper for m in cfg['markers'])]
    if not detected:
        raise ExtractionError('This does not look like a LESCO or FESCO electricity bill.', 'NOT_A_BILL')
    if provider not in detected:
        raise ExtractionError(
            f'This is a {detected[0]} bill, but the selected building uses {provider}.', 'PROVIDER_MISMATCH')

    # Customer ID --------------------------------------------------------------
    ids = re.findall(r'CONSUMER\s+ID\s+(\d{5,12})\b', text, re.I)
    customer_id = _agree('Customer ID', *ids) if ids else None
    if customer_id is None:
        raise ExtractionError('The Customer ID could not be found on this bill.', 'MISSING_FIELD')
    if customer_id != expected_customer_id:
        raise ExtractionError('The Customer ID on this bill does not match the selected building.', 'CUSTOMER_MISMATCH')

    # Payment-code line (most reliable) ----------------------------------------
    efan = re.search(
        r'efan\.gov\.pk/?\s+' + MON + r'\s+(\d{2})\s+-\s+.+?\s+-\s+0*(\d+)\s+-\s+(\d{1,2})\s+' + MON
        + r'\s+(\d{2})\s+-\s+0*(\d+)\s+-', text, re.I)
    efan_month = _month(efan.group(1), efan.group(2)) if efan else None
    efan_payable = Decimal(efan.group(3)) if efan else None
    efan_due = _day(efan.group(4), efan.group(5), efan.group(6)) if efan else None
    efan_after_due = Decimal(efan.group(7)) if efan else None

    # Labelled fields ------------------------------------------------------------
    labelled = re.search(
        r'BILL\s+MONTH\s+DUE\s+DATE.{0,400}?\b' + MON + r'\s+(\d{2})\s+(\d{1,2})\s+' + MON + r'\s+(\d{2})\b',
        text, re.I | re.S)
    label_month = _month(labelled.group(1), labelled.group(2)) if labelled else None
    label_due = _day(labelled.group(3), labelled.group(4), labelled.group(5)) if labelled else None
    label_after_due = None
    if labelled:
        line_end = text.find('\n', labelled.end())
        rest_of_line = text[labelled.end(): line_end if line_end != -1 else None]
        nums = re.findall(r'\b(\d[\d,]{2,})\b', rest_of_line)
        if len(nums) >= 1:
            label_after_due = _amount(nums[0])

    within = re.search(r'PAYABLE\s+WITHIN\s+DUE\s+DATE\s*\n\s*' + NUM + r'\s*$', text, re.I | re.M)
    grand = re.search(r'Grand\s*Total[^\d\n]*' + NUM, text, re.I)
    current = re.search(r'Current\s*Bill[^\d\n]*' + NUM, text, re.I)
    # "UNITS" then the number, either on the next line or on the same line (depends on where the PDF
    # places the number). Only the bill body counts: the BILL HISTORY table also has a UNITS column.
    history_at = upper.find('BILL HISTORY')
    body = text[:history_at] if history_at != -1 else text
    units = re.search(r'\bUNITS[ \t]*(?:\n[ \t]*)?' + NUM + r'(?=[ \t]|$)', body, re.I | re.M)

    billing_month = _agree('billing month', efan_month, label_month)
    if billing_month is None:
        raise ExtractionError('The billing month could not be found on this bill.', 'MISSING_FIELD')
    due_date = _agree('due date', efan_due, label_due)
    payable = _agree('payable amount', efan_payable, _amount(within.group(1)) if within else None,
                     _amount(grand.group(1)) if grand else None)
    if payable is None:
        raise ExtractionError('The payable amount could not be found on this bill.', 'MISSING_FIELD')
    amount_after_due = _agree('amount after due date', efan_after_due, label_after_due)
    current_bill = _amount(current.group(1)) if current else None
    if units is None:
        raise ExtractionError('Units consumed could not be found on this bill.', 'MISSING_FIELD')
    units_consumed = int(units.group(1).replace(',', ''))

    # Plausibility ---------------------------------------------------------------
    today = date.today()
    if billing_month.year < 2000 or _months_between(today.replace(day=1), billing_month) > 1:
        raise ExtractionError('The billing month on this bill is not plausible.', 'IMPLAUSIBLE')
    if not 0 <= units_consumed <= MAX_UNITS:
        raise ExtractionError('The units consumed on this bill are not plausible.', 'IMPLAUSIBLE')
    for label, value in (('payable amount', payable), ('current bill', current_bill), ('amount after due date', amount_after_due)):
        if value is not None and not Decimal('0') <= value <= MAX_AMOUNT:
            raise ExtractionError(f'The {label} on this bill is not plausible.', 'IMPLAUSIBLE')
    if amount_after_due is not None and amount_after_due < payable:
        raise ExtractionError('The amount after due date is lower than the payable amount, so the bill was not saved.', 'IMPLAUSIBLE')
    if due_date is not None and not 0 <= (due_date - billing_month).days <= 120:
        due_date = None  # keep the bill, but never store an implausible due date

    return ExtractedBill(
        provider=provider, customer_id=customer_id, billing_month=billing_month,
        units_consumed=units_consumed, payable_amount=payable, current_bill_amount=current_bill,
        amount_after_due=amount_after_due, due_date=due_date, history=_history(text, billing_month),
    )


def _history(text: str, billing_month: date) -> list[dict]:
    start = re.search(r'BILL\s+HISTORY', text, re.I)
    if not start:
        return []
    section = text[start.end():]
    end = re.search(r'Deferred\s+Amount', section, re.I)
    if end:
        section = section[:end.start()]
    # Row format: MONTH [STATUS] UNITS BILL [PAYMENT], two months per printed line, e.g.
    # "OCT25 EX 239 9874 9874 APR26 EX 237 11427 11427". Status codes (EX, ...) are optional and
    # the payment column can be empty (unpaid month), so only units and the bill amount are required.
    row = re.compile(r'\b' + MON + r'\s?(\d{2})\s+(?:[A-Z][A-Z/.\-]{0,5}\s+){0,2}' + NUM + r'\s+' + NUM
                     + r'(?:\s+' + NUM + r')?(?![\d,])', re.I)
    records: dict[date, dict] = {}
    for match in row.finditer(section):
        month = _month(match.group(1), match.group(2))
        if not 1 <= _months_between(month, billing_month) <= 13:
            continue
        units = int(match.group(3).replace(',', ''))
        amount = _amount(match.group(4))
        if not 0 <= units <= MAX_UNITS or not Decimal('0') <= amount <= MAX_AMOUNT:
            continue
        records[month] = {'billing_month': month, 'units_consumed': units, 'payable_amount': amount}
    return [records[m] for m in sorted(records)]
