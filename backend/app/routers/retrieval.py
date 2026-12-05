"""Interactive bill retrieval and download: the user types the portal's picture code (CAPTCHA).

Flow (both purposes):
  POST /api/buildings/{id}/retrieval-session   or   POST /api/bills/{id}/download-session
      -> {"status": "captcha", "session_id", "captcha_image", ...}
         (or the finished result straight away if the portal shows no CAPTCHA)
  POST /api/retrieval-sessions/{session_id}/submit   {"code": "..."}
      -> wrong code: {"status": "captcha", ...new picture...}
      -> retrieve:   {"status": "completed", "message", "building"}
      -> download:   the PDF itself (application/pdf), verified and never stored
  POST /api/retrieval-sessions/{session_id}/refresh  -> a new picture
  DELETE /api/retrieval-sessions/{session_id}        -> cancel

EnergiQ never reads the picture itself; the signed-in user does.
"""
import base64

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import models
from ..database import get_db
from ..security import regular_user
from ..services.bills import ExtractionError, ProviderError
from ..services.ingestion import ingest_portal_pdf, record_portal_failure
from ..services.portal_sessions import CaptchaChallenge, PortalResult, portal_sessions
from ..services.ratelimit import enforce
from .buildings import building_response, ensure_downloadable, owned_bill, owned_building, verified_pdf_response

router = APIRouter(prefix='/api', tags=['interactive retrieval'])

# Outcomes that end the attempt and are shown on the building's retrieval status.
RECORDED_FAILURES = ('NOT_FOUND', 'TOO_MANY_ATTEMPTS', 'PORTAL_CHANGED', 'PORTAL_TIMEOUT', 'PORTAL_UNAVAILABLE',
                     'BROWSER_MISSING')


class CodeIn(BaseModel):
    code: str = Field(min_length=1, max_length=12)


def _challenge_payload(ch: CaptchaChallenge) -> dict:
    return {
        'status': 'captcha',
        'session_id': ch.session_id,
        'captcha_image': 'data:image/png;base64,' + base64.b64encode(ch.image_png).decode('ascii'),
        'attempts_left': ch.attempts_left,
        'expires_in': ch.expires_in,
        'message': ch.message,
    }


def _provider_error(exc: ProviderError) -> HTTPException:
    status = {'NOT_FOUND': 404, 'SESSION_EXPIRED': 410, 'INVALID_CODE_FORMAT': 422, 'TOO_MANY_ATTEMPTS': 429,
              'BUSY': 503, 'UNSUPPORTED_PROVIDER': 400}.get(exc.code, 503)
    return HTTPException(status, detail={'code': exc.code, 'message': exc.message})


def _finish_retrieval(db: Session, user: models.User, building_id: int, pdf: bytes) -> dict:
    building = owned_building(db, user, building_id)
    try:
        result = ingest_portal_pdf(db, building, pdf)
    except ExtractionError as exc:
        raise HTTPException(422, detail={'code': exc.code, 'message': exc.message})
    return {'status': 'completed', 'message': result['message'], 'building': building_response(db, building.id)}


@router.post('/buildings/{building_id}/retrieval-session')
def start_retrieval(building_id: int, user: models.User = Depends(regular_user), db: Session = Depends(get_db)):
    building = owned_building(db, user, building_id)
    enforce(f'portal-start:{user.id}', 12, 600, 'You have started several retrievals recently. Please wait a few minutes.')
    try:
        result = portal_sessions.start(user_id=user.id, building_id=building.id, provider=building.provider,
                                       customer_id=building.customer_id, purpose='retrieve')
    except ProviderError as exc:
        if exc.code in RECORDED_FAILURES:
            record_portal_failure(db, building.id, exc.message)
        raise _provider_error(exc)
    if isinstance(result, PortalResult):  # the portal showed no CAPTCHA
        return _finish_retrieval(db, user, building.id, result.pdf)
    return _challenge_payload(result)


@router.post('/bills/{bill_id}/download-session')
def start_download(bill_id: int, user: models.User = Depends(regular_user), db: Session = Depends(get_db)):
    bill = owned_bill(db, user, bill_id)
    ensure_downloadable(bill)
    enforce(f'portal-start:{user.id}', 12, 600, 'You have started several downloads recently. Please wait a few minutes.')
    building = bill.building
    try:
        result = portal_sessions.start(user_id=user.id, building_id=building.id, provider=building.provider,
                                       customer_id=building.customer_id, purpose='download', bill_id=bill.id)
    except ProviderError as exc:
        raise _provider_error(exc)
    if isinstance(result, PortalResult):
        return verified_pdf_response(bill, result.pdf)
    return _challenge_payload(result)


@router.post('/retrieval-sessions/{session_id}/submit')
def submit_code(session_id: str, data: CodeIn, user: models.User = Depends(regular_user), db: Session = Depends(get_db)):
    enforce(f'portal-submit:{user.id}', 30, 600, 'Too many attempts. Please wait a few minutes.')
    info = None
    try:
        info = portal_sessions.describe(session_id, user.id)
        result = portal_sessions.submit(session_id, user.id, data.code)
    except ProviderError as exc:
        if info and info['purpose'] == 'retrieve' and exc.code in RECORDED_FAILURES:
            record_portal_failure(db, info['building_id'], exc.message)
        raise _provider_error(exc)
    if isinstance(result, CaptchaChallenge):
        return _challenge_payload(result)
    if info['purpose'] == 'download':
        return verified_pdf_response(owned_bill(db, user, info['bill_id']), result.pdf)
    return _finish_retrieval(db, user, info['building_id'], result.pdf)


@router.post('/retrieval-sessions/{session_id}/refresh')
def refresh_code(session_id: str, user: models.User = Depends(regular_user)):
    enforce(f'portal-refresh:{user.id}', 30, 600, 'Too many new pictures requested. Please wait a few minutes.')
    try:
        return _challenge_payload(portal_sessions.refresh(session_id, user.id))
    except ProviderError as exc:
        raise _provider_error(exc)


@router.delete('/retrieval-sessions/{session_id}')
def cancel_session(session_id: str, user: models.User = Depends(regular_user)):
    portal_sessions.cancel(session_id, user.id)
    return {'message': 'Cancelled.'}
