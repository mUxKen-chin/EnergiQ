"""Buildings, PDF upload, bill history, download verification and dashboard data.

Interactive retrieval and download (the user types the portal's picture code) are in retrieval.py.

Every query is scoped to the authenticated user's own buildings; requests for another
account's building or bill return 404 so their existence is not revealed.
"""
import logging
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from .. import models, schemas
from ..config import settings
from ..constants import METHOD_PDF_UPLOAD, PROVIDERS, RECORD_BILL, mask_customer_id
from ..database import get_db
from ..schemas import check_customer_id
from ..security import regular_user, utcnow
from ..serializers import bill_payload, building_payload, iso, latest_bill_month
from ..services.bills import ExtractionError, extract_bill
from ..services.ingestion import record_failure, store_extracted_bill
from ..services.ratelimit import enforce

log = logging.getLogger('energiq.buildings')
router = APIRouter(prefix='/api', tags=['buildings & bills'])


def owned_building(db: Session, user: models.User, building_id: int, lock: bool = False) -> models.Building:
    query = db.query(models.Building).filter(models.Building.id == building_id, models.Building.user_id == user.id)
    if lock:
        query = query.with_for_update()
    else:
        query = query.options(joinedload(models.Building.bills))
    building = query.first()
    if not building:
        raise HTTPException(404, detail={'code': 'NOT_FOUND', 'message': 'Building not found.'})
    return building


def building_response(db: Session, building_id: int) -> dict:
    """Fresh JSON for one building, including its bills."""
    db.expire_all()
    building = db.query(models.Building).options(joinedload(models.Building.bills)).filter_by(id=building_id).one()
    return building_payload(building)


def _ensure_unique_meter(db: Session, user: models.User, provider: str, customer_id: str, exclude_id: int | None = None):
    query = db.query(models.Building).filter(models.Building.provider == provider, models.Building.customer_id == customer_id)
    if exclude_id is not None:
        query = query.filter(models.Building.id != exclude_id)
    other = query.first()
    if other is None:
        return
    if other.user_id == user.id:
        raise HTTPException(409, detail={'code': 'DUPLICATE_METER',
                                         'message': f'This {provider} Customer ID is already registered as “{other.building_name}”.'})
    raise HTTPException(409, detail={'code': 'METER_TAKEN',
                                     'message': f'This {provider} Customer ID is already registered to another EnergiQ account. '
                                                'Each electricity connection can belong to one account only.'})


# ----------------------------------------------------------------- buildings

@router.get('/buildings')
def list_buildings(user: models.User = Depends(regular_user), db: Session = Depends(get_db)):
    rows = (db.query(models.Building).options(joinedload(models.Building.bills))
            .filter(models.Building.user_id == user.id).order_by(models.Building.created_at).all())
    return [building_payload(b) for b in rows]


@router.post('/buildings', status_code=201)
def add_building(data: schemas.BuildingIn, user: models.User = Depends(regular_user), db: Session = Depends(get_db)):
    _ensure_unique_meter(db, user, data.provider, data.customer_id)
    building = models.Building(user_id=user.id, building_name=data.building_name, customer_id=data.customer_id,
                               provider=data.provider, city=data.city, status='ACTIVE')
    db.add(building)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        _ensure_unique_meter(db, user, data.provider, data.customer_id)
        raise HTTPException(409, detail={'code': 'METER_TAKEN', 'message': 'This Customer ID is already registered.'})
    # Registration never depends on retrieval. The web app then opens the interactive retrieval
    # (the PITC portal requires the user to type a picture code), or the user uploads the PDF.
    return building_response(db, building.id)


@router.get('/buildings/{building_id}')
def get_building(building_id: int, user: models.User = Depends(regular_user), db: Session = Depends(get_db)):
    return building_payload(owned_building(db, user, building_id))


@router.patch('/buildings/{building_id}')
def update_building(building_id: int, data: schemas.BuildingPatch, user: models.User = Depends(regular_user),
                    db: Session = Depends(get_db)):
    building = owned_building(db, user, building_id, lock=True)
    changes = data.model_dump(exclude_unset=True, exclude_none=True)
    provider = changes.get('provider', building.provider)
    customer_id = changes.get('customer_id', building.customer_id)
    meter_changed = (provider, customer_id) != (building.provider, building.customer_id)
    if meter_changed:
        try:
            check_customer_id(provider, customer_id)
        except ValueError as exc:
            raise HTTPException(422, detail={'code': 'VALIDATION_ERROR', 'message': str(exc)})
        has_bills = db.query(models.Bill.id).filter(models.Bill.building_id == building.id).first() is not None
        if has_bills:
            raise HTTPException(409, detail={'code': 'METER_LOCKED',
                                             'message': 'The provider and Customer ID cannot be changed after bills have been '
                                                        'stored, because the stored bills belong to that connection. '
                                                        'Add a new building for a different connection instead.'})
        _ensure_unique_meter(db, user, provider, customer_id, exclude_id=building.id)
    if 'building_name' in changes:
        building.building_name = changes['building_name']
    if 'city' in changes:
        building.city = changes['city']
    if 'status' in changes:
        building.status = changes['status']
    building.provider, building.customer_id = provider, customer_id
    if meter_changed:
        building.retrieval_status, building.retrieval_message, building.retrieval_updated_at = 'IDLE', None, None
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, detail={'code': 'METER_TAKEN', 'message': 'This Customer ID is already registered.'})
    return building_response(db, building.id)


@router.delete('/buildings/{building_id}')
def delete_building(building_id: int, user: models.User = Depends(regular_user), db: Session = Depends(get_db)):
    building = owned_building(db, user, building_id, lock=True)
    db.delete(building)
    db.commit()
    return {'message': 'The building and its bill history were deleted.'}


# ----------------------------------------------------------------- ingestion

@router.post('/buildings/{building_id}/upload-bill')
def upload_bill(building_id: int, file: UploadFile = File(...), user: models.User = Depends(regular_user),
                db: Session = Depends(get_db)):
    building = owned_building(db, user, building_id)
    enforce(f'upload:{user.id}', 20, 600, 'Too many uploads. Please wait a few minutes.')
    limit = settings.upload_max_mb * 1024 * 1024
    if not (file.filename or '').lower().endswith('.pdf') or file.content_type not in ('application/pdf', 'application/x-pdf', 'application/octet-stream'):
        raise HTTPException(415, detail={'code': 'NOT_PDF', 'message': 'Upload the electricity bill as a PDF file.'})
    content = file.file.read(limit + 1)
    if len(content) > limit:
        raise HTTPException(413, detail={'code': 'TOO_LARGE', 'message': f'The PDF must be smaller than {settings.upload_max_mb} MB.'})
    try:
        data = extract_bill(content, building.provider, building.customer_id)
    except ExtractionError as exc:
        record_failure(db, building.id, METHOD_PDF_UPLOAD, exc.message)
        db.commit()
        raise HTTPException(422, detail={'code': exc.code, 'message': exc.message})
    finally:
        del content  # the uploaded PDF is never stored
    try:
        result = store_extracted_bill(db, building, data, METHOD_PDF_UPLOAD)
        building.retrieval_status = 'SUCCESS'  # the status line shows the latest successful bill update
        building.retrieval_message = result['message'].replace(' saved;', ' saved from the uploaded PDF;').replace(' updated;', ' updated from the uploaded PDF;')
        building.retrieval_updated_at = utcnow()
        db.commit()
    except Exception:
        db.rollback()
        log.exception('Storing uploaded bill failed for building %s', building.id)
        raise HTTPException(500, detail={'code': 'STORE_FAILED', 'message': 'The bill was read but could not be saved. Please try again.'})
    return {'message': result['message'], 'building': building_response(db, building.id)}


@router.get('/buildings/{building_id}/bills')
def building_bills(building_id: int, user: models.User = Depends(regular_user), db: Session = Depends(get_db)):
    building = owned_building(db, user, building_id)
    latest = latest_bill_month(building)
    return [bill_payload(b, latest) for b in sorted(building.bills, key=lambda b: b.billing_month, reverse=True)]


@router.get('/buildings/{building_id}/retrieval-attempts')
def retrieval_attempts(building_id: int, user: models.User = Depends(regular_user), db: Session = Depends(get_db)):
    building = owned_building(db, user, building_id)
    rows = (db.query(models.BillRetrievalAttempt).filter_by(building_id=building.id)
            .order_by(models.BillRetrievalAttempt.created_at.desc()).limit(50).all())
    return [{'id': x.id, 'method': x.retrieval_method, 'status': x.status, 'message': x.message,
             'created_at': iso(x.created_at)} for x in rows]


@router.get('/notifications')
def notifications(user: models.User = Depends(regular_user), db: Session = Depends(get_db)):
    rows = (db.query(models.BillRetrievalAttempt, models.Building.building_name)
            .join(models.Building, models.Building.id == models.BillRetrievalAttempt.building_id)
            .filter(models.Building.user_id == user.id)
            .order_by(models.BillRetrievalAttempt.created_at.desc()).limit(15).all())
    return [{'id': a.id, 'building_id': a.building_id, 'building_name': name, 'method': a.retrieval_method,
             'status': a.status, 'message': a.message, 'created_at': iso(a.created_at)} for a, name in rows]


# ----------------------------------------------------------------- bills

def owned_bill(db: Session, user: models.User, bill_id: int) -> models.Bill:
    bill = (db.query(models.Bill).join(models.Building)
            .filter(models.Bill.id == bill_id, models.Building.user_id == user.id).first())
    if not bill:
        raise HTTPException(404, detail={'code': 'NOT_FOUND', 'message': 'Bill not found.'})
    return bill


@router.get('/bills/{bill_id}')
def bill_detail(bill_id: int, user: models.User = Depends(regular_user), db: Session = Depends(get_db)):
    bill = owned_bill(db, user, bill_id)
    latest = latest_bill_month(bill.building)
    payload = bill_payload(bill, latest)
    payload['building'] = {'id': bill.building.id, 'name': bill.building.building_name, 'provider': bill.building.provider}
    return payload


def ensure_downloadable(bill: models.Bill):
    """Only the latest full bill is still published by the provider portal."""
    if bill.record_type != RECORD_BILL or bill.billing_month != latest_bill_month(bill.building):
        raise HTTPException(409, detail={'code': 'ORIGINAL_UNAVAILABLE',
                                         'message': f'The original PDF for {bill.billing_month.strftime("%b %Y")} is no longer available. '
                                                    'The provider portal only publishes the current bill; this record was kept from the bill history.'})


def verified_pdf_response(bill: models.Bill, pdf: bytes) -> Response:
    """Check that a PDF fetched from the portal really is this bill, then stream it (never stored)."""
    building = bill.building
    try:
        fetched = extract_bill(pdf, building.provider, building.customer_id)
    except ExtractionError:
        raise HTTPException(502, detail={'code': 'UNVERIFIED_DOCUMENT',
                                         'message': 'The provider returned a document that could not be verified as your bill. Please try again later.'})
    if fetched.billing_month != bill.billing_month:
        raise HTTPException(409, detail={'code': 'NEWER_BILL_AVAILABLE',
                                         'message': f'The provider portal now shows the {fetched.billing_month.strftime("%b %Y")} bill '
                                                    f'instead of {bill.billing_month.strftime("%b %Y")}. Retrieve the new bill first, then download it.'})
    filename = f'EnergiQ_{building.provider}_{bill.billing_month.strftime("%Y-%m")}_ending-{building.customer_id[-4:]}.pdf'
    return Response(content=pdf, media_type='application/pdf', headers={
        'Content-Disposition': f'attachment; filename="{filename}"',
        'Cache-Control': 'no-store, private',
        'X-Content-Type-Options': 'nosniff',
    })


# ----------------------------------------------------------------- dashboard

def _round(value):
    return round(float(value), 2) if value is not None else None


def building_summary(building: models.Building) -> dict:
    bills = sorted(building.bills, key=lambda b: b.billing_month, reverse=True)
    latest = bills[0] if bills else None
    def months_before_latest(b):
        return (latest.billing_month.year - b.billing_month.year) * 12 + latest.billing_month.month - b.billing_month.month

    # The latest 12 billing months (e.g. Nov 2025 - Oct 2026 for an Oct 2026 bill).
    window = [b for b in bills if latest and months_before_latest(b) < 12]
    amounts = [b.payable_amount for b in window if b.payable_amount is not None]
    units = [b.units_consumed for b in window if b.units_consumed is not None]
    paired = [(b.payable_amount, b.units_consumed) for b in window
              if b.payable_amount is not None and b.units_consumed]
    cost_per_unit = (sum(a for a, _ in paired) / sum(u for _, u in paired)) if paired else None
    previous = bills[1] if len(bills) > 1 else None
    change = None
    if latest and previous and latest.payable_amount is not None and previous.payable_amount:
        change = (latest.payable_amount - previous.payable_amount) / previous.payable_amount * 100
    return {
        'id': building.id, 'name': building.building_name, 'provider': building.provider,
        'customer_id_masked': mask_customer_id(building.customer_id), 'status': building.status,
        'records': len(bills),
        'latest_month': latest.billing_month.strftime('%b %Y') if latest else None,
        'latest_amount': _round(latest.payable_amount) if latest else None,
        'latest_units': latest.units_consumed if latest else None,
        'change_vs_previous_pct': _round(change),
        'months_in_window': len(window),
        'total_amount_12m': _round(sum(amounts)) if amounts else None,
        'average_amount_12m': _round(sum(amounts) / len(amounts)) if amounts else None,
        'total_units_12m': sum(units) if units else None,
        'average_units_12m': _round(Decimal(sum(units)) / len(units)) if units else None,
        'average_cost_per_unit': _round(cost_per_unit),
    }


@router.get('/dashboard/overview')
def dashboard_overview(user: models.User = Depends(regular_user), db: Session = Depends(get_db)):
    rows = (db.query(models.Building).options(joinedload(models.Building.bills))
            .filter(models.Building.user_id == user.id).order_by(models.Building.created_at).all())
    summaries = [building_summary(b) for b in rows]
    with_amounts = [s for s in summaries if s['latest_amount'] is not None]
    return {
        'generated_on': date.today().isoformat(),
        'providers': {code: {'customer_id_length': cfg['customer_id_length']} for code, cfg in PROVIDERS.items()},
        'totals': {
            'buildings': len(rows),
            'latest_amount_all_buildings': _round(sum(s['latest_amount'] for s in with_amounts)) if with_amounts else None,
            'bill_records': sum(s['records'] for s in summaries),
        },
        'buildings': summaries,
    }
