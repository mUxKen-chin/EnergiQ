"""Administrator endpoints. All require an authenticated ADMIN account (enforced server-side)."""
import os
import time
from datetime import timedelta

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy import func, or_, text
from sqlalchemy.orm import Session

from .. import models, schemas
from ..config import settings
from ..constants import ACCOUNT_ACTIVE, ACCOUNT_DEACTIVATED, ACCOUNT_INACTIVE, OTP_ACCOUNT_RESTORE, PROVIDERS, mask_customer_id
from ..database import get_db
from ..security import admin_user, revoke_user_sessions, utcnow
from ..serializers import iso
from ..services import notifications
from ..services import otp as otp_service
from ..services.portal_sessions import portal_sessions
from ..services.ratelimit import enforce

router = APIRouter(prefix='/api/admin', tags=['admin'])


def log_admin(db: Session, admin: models.User, action: str, target: str, target_id, description: str):
    # Descriptions never contain passwords, codes or tokens.
    db.add(models.AdminActivityLog(administrator_id=admin.id, action_type=action, target_entity=target,
                                   target_entity_id=str(target_id), description=description))


def _user_or_404(db: Session, user_id: int, lock: bool = False) -> models.User:
    query = db.query(models.User).filter(models.User.id == user_id, models.User.role == 'USER')
    if lock:
        query = query.with_for_update()
    user = query.first()
    if not user:
        raise HTTPException(404, detail={'code': 'NOT_FOUND', 'message': 'User not found.'})
    return user


def _user_row(user: models.User, building_count: int) -> dict:
    return {'id': user.id, 'full_name': user.full_name, 'email': user.email, 'status': user.status,
            'deleted_at': iso(user.deleted_at), 'created_at': iso(user.created_at), 'building_count': building_count}


@router.get('/dashboard')
def admin_dashboard(admin: models.User = Depends(admin_user), db: Session = Depends(get_db)):
    def users(status=None):
        query = db.query(func.count(models.User.id)).filter(models.User.role == 'USER')
        return (query.filter(models.User.status == status) if status else query).scalar()

    ratings = db.query(func.avg(models.AccountDeactivationFeedback.rating),
                       func.count(models.AccountDeactivationFeedback.id)).one()
    since = utcnow() - timedelta(days=7)
    attempts = dict(db.query(models.BillRetrievalAttempt.status, func.count(models.BillRetrievalAttempt.id))
                    .filter(models.BillRetrievalAttempt.created_at >= since)
                    .group_by(models.BillRetrievalAttempt.status).all())
    logs = (db.query(models.AdminActivityLog).order_by(models.AdminActivityLog.created_at.desc()).limit(8).all())
    return {
        'total_users': users(), 'active_users': users(ACCOUNT_ACTIVE), 'inactive_users': users(ACCOUNT_INACTIVE),
        'deactivated_users': users(ACCOUNT_DEACTIVATED),
        'total_buildings': db.query(func.count(models.Building.id)).scalar(),
        'active_buildings': db.query(func.count(models.Building.id)).filter(models.Building.status == 'ACTIVE').scalar(),
        'inactive_buildings': db.query(func.count(models.Building.id)).filter(models.Building.status == 'INACTIVE').scalar(),
        'total_bill_records': db.query(func.count(models.Bill.id)).scalar(),
        'retrievals_7d': {'success': attempts.get('SUCCESS', 0), 'failed': attempts.get('FAILED', 0)},
        'deactivation_feedback_count': ratings[1],
        'average_deactivation_rating': round(float(ratings[0]), 2) if ratings[0] is not None else None,
        'recent_logs': [{'id': x.id, 'action': x.action_type, 'description': x.description, 'created_at': iso(x.created_at)} for x in logs],
    }


@router.get('/users')
def admin_users(q: str = '', status: str = '', admin: models.User = Depends(admin_user), db: Session = Depends(get_db)):
    counts = (db.query(models.Building.user_id, func.count(models.Building.id)).group_by(models.Building.user_id).subquery())
    query = (db.query(models.User, func.coalesce(counts.c.count, 0))
             .outerjoin(counts, counts.c.user_id == models.User.id).filter(models.User.role == 'USER'))
    q = q.strip()[:100]
    if q:
        pattern = '%' + q.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'
        query = query.filter(or_(models.User.full_name.ilike(pattern, escape='\\'), models.User.email.ilike(pattern, escape='\\')))
    if status in (ACCOUNT_ACTIVE, ACCOUNT_INACTIVE, ACCOUNT_DEACTIVATED):
        query = query.filter(models.User.status == status)
    return [_user_row(u, n) for u, n in query.order_by(models.User.created_at.desc()).limit(500).all()]


@router.get('/users/{user_id}')
def admin_user_detail(user_id: int, admin: models.User = Depends(admin_user), db: Session = Depends(get_db)):
    user = _user_or_404(db, user_id)
    feedback = (db.query(models.AccountDeactivationFeedback).filter_by(user_id=user.id)
                .order_by(models.AccountDeactivationFeedback.created_at.desc()).all())
    buildings = []
    for b in user.buildings:
        buildings.append({'id': b.id, 'name': b.building_name, 'provider': b.provider, 'status': b.status,
                          'customer_id_masked': mask_customer_id(b.customer_id), 'bill_records': len(b.bills),
                          'retrieval_status': b.retrieval_status})
    return {**_user_row(user, len(buildings)), 'buildings': buildings,
            'deactivation_feedback': [{'id': f.id, 'reason': f.reason, 'rating': f.rating,
                                       'additional_feedback': f.additional_feedback, 'created_at': iso(f.created_at)} for f in feedback]}


@router.patch('/users/{user_id}/status')
def admin_set_status(user_id: int, data: schemas.AdminStatusPatch, background: BackgroundTasks,
                     admin: models.User = Depends(admin_user),
                     db: Session = Depends(get_db)):
    user = _user_or_404(db, user_id, lock=True)
    if user.status == ACCOUNT_DEACTIVATED:
        raise HTTPException(409, detail={'code': 'OWNER_DEACTIVATED',
                                         'message': 'This account was deactivated by its owner. Only the owner can restore it '
                                                    'by verifying their email. You can send them a restoration email.'})
    if user.status == data.status:
        raise HTTPException(409, detail={'code': 'NO_CHANGE', 'message': f'The account is already {data.status.lower()}.'})
    user.status = data.status
    if data.status == ACCOUNT_INACTIVE:
        revoke_user_sessions(db, user.id)
        log_admin(db, admin, 'USER_SUSPENDED', 'USER', user.id,
                  f'Suspended account {user.email}. Reason sent to user: acceptable use breach')
        background.add_task(notifications.send_suspended, user.email, user.full_name)
    else:
        log_admin(db, admin, 'USER_REACTIVATED', 'USER', user.id, f'Lifted suspension of account {user.email}')
        background.add_task(notifications.send_suspension_lifted, user.email, user.full_name)
    db.commit()
    return {'id': user.id, 'status': user.status}


@router.post('/users/{user_id}/send-restoration-email')
def admin_send_restoration_email(user_id: int, admin: models.User = Depends(admin_user), db: Session = Depends(get_db)):
    """Send the owner the standard restoration code. The owner still has to verify it themselves."""
    user = _user_or_404(db, user_id)
    if user.status != ACCOUNT_DEACTIVATED:
        raise HTTPException(409, detail={'code': 'NOT_DEACTIVATED', 'message': 'Restoration emails are only for deactivated accounts.'})
    enforce(f'admin-restore-email:{user.id}', 3, 3600, 'Restoration emails were sent to this user recently. Please wait before sending another.')
    if not otp_service.issue_code(db, user, OTP_ACCOUNT_RESTORE):
        raise HTTPException(429, detail={'code': 'RATE_LIMITED', 'message': 'A restoration email was sent to this user very recently. Please wait before sending another.'})
    log_admin(db, admin, 'RESTORATION_EMAIL_SENT', 'USER', user.id, f'Sent an account restoration email to {user.email}')
    db.commit()
    return {'message': f'A restoration email was sent to {user.email}. The owner must enter the code to restore the account.'}


@router.delete('/users/{user_id}')
def admin_delete_user(user_id: int, admin: models.User = Depends(admin_user)):
    raise HTTPException(405, detail={'code': 'NOT_ALLOWED', 'message': 'Permanent account deletion is disabled. Account history is retained.'})


@router.get('/deactivation-feedback')
def admin_deactivation_feedback(admin: models.User = Depends(admin_user), db: Session = Depends(get_db)):
    rows = (db.query(models.AccountDeactivationFeedback, models.User.email)
            .join(models.User, models.User.id == models.AccountDeactivationFeedback.user_id)
            .order_by(models.AccountDeactivationFeedback.created_at.desc()).limit(500).all())
    return [{'id': f.id, 'user_id': f.user_id, 'user_email': email, 'reason': f.reason, 'rating': f.rating,
             'additional_feedback': f.additional_feedback, 'created_at': iso(f.created_at)} for f, email in rows]


@router.get('/buildings')
def admin_buildings(q: str = '', admin: models.User = Depends(admin_user), db: Session = Depends(get_db)):
    bill_counts = db.query(models.Bill.building_id, func.count(models.Bill.id)).group_by(models.Bill.building_id).subquery()
    query = (db.query(models.Building, models.User, func.coalesce(bill_counts.c.count, 0))
             .join(models.User, models.User.id == models.Building.user_id)
             .outerjoin(bill_counts, bill_counts.c.building_id == models.Building.id))
    q = q.strip()[:100]
    if q:
        pattern = '%' + q.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'
        query = query.filter(or_(models.Building.building_name.ilike(pattern, escape='\\'),
                                 models.User.email.ilike(pattern, escape='\\'), models.Building.city.ilike(pattern, escape='\\')))
    rows = query.order_by(models.Building.created_at.desc()).limit(1000).all()
    return [{'id': b.id, 'name': b.building_name, 'city': b.city, 'provider': b.provider,
             'customer_id_masked': mask_customer_id(b.customer_id), 'status': b.status,
             'retrieval_status': b.retrieval_status, 'bill_records': n, 'owner_id': u.id, 'owner_name': u.full_name,
             'owner_email': u.email, 'owner_status': u.status, 'created_at': iso(b.created_at)} for b, u, n in rows]


@router.get('/activity-logs')
def activity_logs(q: str = '', admin: models.User = Depends(admin_user), db: Session = Depends(get_db)):
    query = (db.query(models.AdminActivityLog, models.User.email)
             .join(models.User, models.User.id == models.AdminActivityLog.administrator_id))
    q = q.strip()[:100]
    if q:
        pattern = '%' + q.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'
        query = query.filter(or_(models.AdminActivityLog.action_type.ilike(pattern, escape='\\'),
                                 models.AdminActivityLog.description.ilike(pattern, escape='\\')))
    rows = query.order_by(models.AdminActivityLog.created_at.desc()).limit(300).all()
    return [{'id': x.id, 'administrator_id': x.administrator_id, 'administrator_email': email, 'action_type': x.action_type,
             'target_entity': x.target_entity, 'target_entity_id': x.target_entity_id, 'description': x.description,
             'created_at': iso(x.created_at)} for x, email in rows]


def _chromium_status() -> dict:
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            path = p.chromium.executable_path
        return {'ok': bool(path and os.path.exists(path)),
                'detail': 'Chromium is installed for Playwright.' if path and os.path.exists(path)
                else 'Chromium is missing. Run: python -m playwright install chromium'}
    except Exception as exc:
        return {'ok': False, 'detail': f'Playwright is not available ({type(exc).__name__}).'}


@router.get('/system-status')
def system_status(admin: models.User = Depends(admin_user), db: Session = Depends(get_db)):
    started = time.perf_counter()
    db.execute(text('SELECT 1'))
    db_ms = round((time.perf_counter() - started) * 1000, 1)
    revision = db.execute(text('SELECT version_num FROM alembic_version')).scalar()
    since = utcnow() - timedelta(hours=24)
    attempts = dict(db.query(models.BillRetrievalAttempt.status, func.count(models.BillRetrievalAttempt.id))
                    .filter(models.BillRetrievalAttempt.created_at >= since)
                    .group_by(models.BillRetrievalAttempt.status).all())
    last_failure = (db.query(models.BillRetrievalAttempt).filter(models.BillRetrievalAttempt.status == 'FAILED')
                    .order_by(models.BillRetrievalAttempt.created_at.desc()).first())
    return {
        'checked_at': iso(utcnow()),
        'database': {'ok': True, 'latency_ms': db_ms, 'migration': revision},
        'email': {'ok': settings.smtp_configured,
                  'detail': f'SMTP configured ({settings.smtp_host}:{settings.smtp_port}).' if settings.smtp_configured
                  else 'SMTP is not configured; password reset and restoration emails cannot be sent.'},
        'chromium': _chromium_status(),
        'retrieval': {'success_24h': attempts.get('SUCCESS', 0), 'failed_24h': attempts.get('FAILED', 0),
                      'in_progress': portal_sessions.active_count(), 'max_concurrent': settings.max_portal_sessions,
                      'timeout_seconds': settings.lesco_api_timeout,
                      'last_failure': {'message': last_failure.message, 'created_at': iso(last_failure.created_at)} if last_failure else None},
        'configuration': {'providers': {k: {'url': v['url'], 'customer_id_length': v['customer_id_length']} for k, v in PROVIDERS.items()},
                          'upload_max_mb': settings.upload_max_mb, 'cookie_secure': settings.cookie_secure,
                          'access_token_minutes': settings.access_token_minutes, 'refresh_token_days': settings.refresh_token_days,
                          'frontend_url': settings.frontend_url},
    }
