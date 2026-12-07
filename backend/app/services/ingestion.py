"""Unified bill storage.

Portal retrieval and PDF upload both end in ``store_extracted_bill`` so validation,
duplicate handling and history rules are identical for both ingestion paths.
"""
from __future__ import annotations

import logging

from sqlalchemy.orm import Session

from ..constants import METHOD_AUTOMATIC, RECORD_BILL, RECORD_HISTORY, RETRIEVAL_FAILED, RETRIEVAL_IN_PROGRESS, RETRIEVAL_SUCCESS
from ..database import SessionLocal
from ..models import Bill, BillRetrievalAttempt, Building
from ..security import utcnow
from .bills import ExtractedBill, ExtractionError

log = logging.getLogger('energiq.ingestion')

def store_extracted_bill(db: Session, building: Building, data: ExtractedBill, method: str) -> dict:
    """Insert or update the bill and its history rows in a single transaction.

    Rules:
    * One row per building and billing month (enforced by a unique constraint).
    * A full bill replaces a history-only row for the same month.
    * History rows never overwrite an existing row, so a full bill is never downgraded and
      previously stored history is never changed by a later bill.
    """
    # Lock the building row so two concurrent ingestions for the same building serialise.
    db.query(Building).filter(Building.id == building.id).with_for_update().one()
    existing = {b.billing_month: b for b in db.query(Bill).filter(Bill.building_id == building.id).all()}

    bill = existing.get(data.billing_month)
    created = bill is None
    if created:
        bill = Bill(building_id=building.id, billing_month=data.billing_month)
        db.add(bill)
    bill.record_type = RECORD_BILL
    bill.units_consumed = data.units_consumed
    bill.current_bill_amount = data.current_bill_amount
    bill.payable_amount = data.payable_amount
    bill.amount_after_due = data.amount_after_due
    bill.due_date = data.due_date
    bill.retrieval_method = method
    bill.retrieval_status = 'SUCCESS'

    history_added = 0
    for row in data.history:
        if row['billing_month'] in existing or row['billing_month'] == data.billing_month:
            continue
        db.add(Bill(building_id=building.id, billing_month=row['billing_month'], record_type=RECORD_HISTORY,
                    units_consumed=row['units_consumed'], payable_amount=row['payable_amount'],
                    retrieval_method=method, retrieval_status='SUCCESS'))
        history_added += 1

    month_label = data.billing_month.strftime('%b %Y')
    if history_added == 0:
        history_note = 'no new earlier months in its bill history.'
    elif history_added == 1:
        history_note = '1 earlier month added from its bill history.'
    else:
        history_note = f'{history_added} earlier months added from its bill history.'
    message = f'{month_label} bill {"saved" if created else "updated"}; {history_note}'
    db.add(BillRetrievalAttempt(building_id=building.id, retrieval_method=method, status='SUCCESS', message=message))
    db.flush()
    return {'bill_id': bill.id, 'billing_month': data.billing_month, 'created': created,
            'history_added': history_added, 'message': message}


def record_failure(db: Session, building_id: int, method: str, message: str):
    db.add(BillRetrievalAttempt(building_id=building_id, retrieval_method=method, status='FAILED', message=message[:1000]))


def _finish(db: Session, building_id: int, status: str, message: str, failure: bool = False):
    db.rollback()
    building = db.get(Building, building_id)
    if building is None:
        return
    building.retrieval_status = status
    building.retrieval_message = message
    building.retrieval_updated_at = utcnow()
    if failure:
        record_failure(db, building_id, METHOD_AUTOMATIC, message)
    db.commit()


def recover_interrupted_jobs() -> int:
    """Called at startup: clears PENDING/RUNNING states left by the former background retrieval jobs."""
    db = SessionLocal()
    try:
        rows = db.query(Building).filter(Building.retrieval_status.in_(RETRIEVAL_IN_PROGRESS)).all()
        for building in rows:
            building.retrieval_status = RETRIEVAL_FAILED
            building.retrieval_message = 'Retrieval was interrupted because the server restarted. Please try again.'
            building.retrieval_updated_at = utcnow()
        db.commit()
        return len(rows)
    finally:
        db.close()


def ingest_portal_pdf(db: Session, building: Building, pdf: bytes) -> dict:
    """Store a bill obtained through an interactive portal session (same pipeline as every other path).

    Raises ExtractionError (after recording the failure) when the PDF is not a valid bill for this building.
    """
    from .bills import extract_bill
    try:
        data = extract_bill(pdf, building.provider, building.customer_id)
    except ExtractionError as exc:
        if exc.code in ('NOT_A_BILL', 'NO_TEXT', 'INVALID_PDF'):
            exc = ExtractionError(f'The {building.provider} portal did not return a bill for this Customer ID. '
                                  'Check the Customer ID, or upload the bill PDF instead.', 'NOT_FOUND')
        _finish(db, building.id, RETRIEVAL_FAILED, exc.message, failure=True)
        raise exc
    result = store_extracted_bill(db, building, data, METHOD_AUTOMATIC)
    building.retrieval_status = RETRIEVAL_SUCCESS
    building.retrieval_message = result['message']
    building.retrieval_updated_at = utcnow()
    db.commit()
    return result


def record_portal_failure(db: Session, building_id: int, message: str):
    """A retrieval session ended without a bill (portal error, not found, too many wrong codes)."""
    _finish(db, building_id, RETRIEVAL_FAILED, message, failure=True)
