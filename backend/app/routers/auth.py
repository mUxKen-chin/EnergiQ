"""Registration, login, sessions, password management, password reset and account restoration."""
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from .. import models, schemas
from ..config import settings
from ..constants import ACCOUNT_ACTIVE, ACCOUNT_DEACTIVATED, ACCOUNT_INACTIVE, OTP_ACCOUNT_RESTORE, OTP_PASSWORD_RESET
from ..database import get_db
from ..security import (ACCESS_COOKIE, REFRESH_COOKIE, clear_session_cookies, create_session, current_user,
                        decode_token, hash_password, revoke_user_sessions, rotate_session, set_session_cookies,
                        utcnow, verify_password)
from ..serializers import building_payload, user_payload
from ..services import notifications
from ..services import otp as otp_service
from ..services.ratelimit import client_ip, enforce

router = APIRouter(prefix='/api/auth', tags=['auth'])

def invalid_login() -> HTTPException:
    # A new instance per raise: re-raising one shared exception object makes its traceback grow forever.
    return HTTPException(401, detail={'code': 'INVALID_CREDENTIALS', 'message': 'Invalid email or password.'})


def _find_user(db: Session, email: str) -> models.User | None:
    return db.query(models.User).filter(func.lower(models.User.email) == email.lower()).first()


def me_payload(db: Session, user: models.User) -> dict:
    if user.role != 'USER':
        return {'user': user_payload(user), 'buildings': []}
    rows = (db.query(models.Building).options(joinedload(models.Building.bills))
            .filter(models.Building.user_id == user.id).order_by(models.Building.created_at).all())
    return {'user': user_payload(user), 'buildings': [building_payload(b) for b in rows]}


@router.post('/register')
def register(data: schemas.RegisterIn, request: Request, response: Response, background: BackgroundTasks,
             db: Session = Depends(get_db)):
    enforce(f'register:{client_ip(request)}', 10, 3600, 'Too many registration attempts. Please try again later.')
    email = data.email.lower()
    existing = _find_user(db, email)
    if existing:
        if existing.status == ACCOUNT_DEACTIVATED and existing.role == 'USER':
            raise HTTPException(409, detail={
                'code': 'ACCOUNT_DEACTIVATED',
                'message': 'A deactivated EnergiQ account already uses this email. You can restore it, '
                           'including its buildings and bill history, after verifying your email.'})
        raise HTTPException(409, detail={'code': 'EMAIL_IN_USE', 'message': 'An account with this email already exists.'})
    user = models.User(full_name=data.full_name, email=email, password_hash=hash_password(data.password),
                       role='USER', status=ACCOUNT_ACTIVE)
    db.add(user)
    try:
        db.flush()
    except IntegrityError:  # the same email was registered concurrently
        db.rollback()
        raise HTTPException(409, detail={'code': 'EMAIL_IN_USE', 'message': 'An account with this email already exists.'})
    access, refresh, _ = create_session(user, db)
    db.commit()
    set_session_cookies(response, access, refresh)
    background.add_task(notifications.send_welcome, user.email, user.full_name)
    return me_payload(db, user)


@router.post('/login')
def login(data: schemas.LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    ip = client_ip(request)
    enforce(f'login-ip:{ip}', 30, 300, 'Too many sign-in attempts. Please wait a few minutes and try again.')
    enforce(f'login:{ip}:{data.email.lower()}', 8, 300, 'Too many sign-in attempts. Please wait a few minutes and try again.')
    user = _find_user(db, data.email)
    # Always run a password verification so response time does not reveal whether the account exists.
    password_ok = verify_password(data.password, user.password_hash if user else None)
    # Suspended and deactivated accounts receive exactly the same response as a wrong password.
    if not user or not password_ok or user.status != ACCOUNT_ACTIVE:
        raise invalid_login()
    access, refresh, _ = create_session(user, db)
    db.commit()
    set_session_cookies(response, access, refresh)
    return me_payload(db, user)


@router.post('/refresh')
def refresh_session(request: Request, response: Response, db: Session = Depends(get_db)):
    token = request.cookies.get(REFRESH_COOKIE)
    if not token:
        raise HTTPException(401, detail={'code': 'NOT_AUTHENTICATED', 'message': 'Please sign in to continue.'})
    try:
        user, access, refresh = rotate_session(token, db)
    except HTTPException as exc:
        # Clear the stale cookies on the 401 itself so the browser stops sending them.
        failed = JSONResponse(status_code=exc.status_code, content={'detail': exc.detail})
        clear_session_cookies(failed)
        return failed
    set_session_cookies(response, access, refresh)
    return {'user': user_payload(user)}


@router.post('/logout')
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    """Idempotent. Revokes the server-side session even if the access token already expired."""
    for cookie, kind in ((ACCESS_COOKIE, 'access'), (REFRESH_COOKIE, 'refresh')):
        token = request.cookies.get(cookie)
        if not token:
            continue
        try:
            payload = decode_token(token, kind, verify_exp=False)
        except HTTPException:
            continue
        row = db.get(models.AuthSession, str(payload.get('sid')))
        if row and row.revoked_at is None and str(row.user_id) == str(payload.get('sub')):
            row.revoked_at = utcnow()
    db.commit()
    clear_session_cookies(response)
    return {'message': 'You have been signed out.'}


@router.get('/me')
def me(user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    return me_payload(db, user)


@router.post('/change-password')
def change_password(data: schemas.PasswordChange, response: Response, background: BackgroundTasks,
                    user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    enforce(f'change-password:{user.id}', 5, 900)
    if not verify_password(data.current_password, user.password_hash):
        raise HTTPException(400, detail={'code': 'WRONG_PASSWORD', 'message': 'Your current password is incorrect.'})
    if verify_password(data.new_password, user.password_hash):
        raise HTTPException(400, detail={'code': 'SAME_PASSWORD', 'message': 'Choose a password you are not currently using.'})
    user.password_hash = hash_password(data.new_password)
    revoke_user_sessions(db, user.id)
    db.commit()
    clear_session_cookies(response)
    background.add_task(notifications.send_password_changed, user.email, user.full_name)
    return {'message': 'Password changed. Please sign in again with your new password.'}


@router.post('/deactivate')
def deactivate_account(data: schemas.AccountDeactivationIn, response: Response, background: BackgroundTasks,
                       user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    if user.role != 'USER':
        raise HTTPException(403, detail={'code': 'FORBIDDEN', 'message': 'Administrator accounts cannot be deactivated.'})
    enforce(f'deactivate:{user.id}', 5, 900)
    if not verify_password(data.password, user.password_hash):
        raise HTTPException(400, detail={'code': 'WRONG_PASSWORD', 'message': 'Your password is incorrect.'})
    if data.reason or data.rating is not None or (data.additional_feedback or '').strip():
        db.add(models.AccountDeactivationFeedback(user_id=user.id, reason=data.reason, rating=data.rating,
                                                  additional_feedback=(data.additional_feedback or '').strip() or None))
    user.status = ACCOUNT_DEACTIVATED
    user.deleted_at = utcnow()
    revoke_user_sessions(db, user.id)
    db.commit()
    clear_session_cookies(response)
    background.add_task(notifications.send_deactivated, user.email, user.full_name)
    return {'message': 'Your account has been deactivated. Your buildings and bill history are kept and can be '
                       'restored later by verifying your email.'}


# ----------------------------------------------------------------- password reset (forgot password)

def _otp_limits(request: Request, flow: str, email: str):
    ip = client_ip(request)
    enforce(f'{flow}-request-ip:{ip}', 10, 900, 'Too many code requests. Please wait and try again.')
    enforce(f'{flow}-request:{email.lower()}', 3, 900, 'Too many code requests for this email. Please wait 15 minutes.')


@router.post('/password-reset/request')
def password_reset_request(data: schemas.EmailIn, request: Request, db: Session = Depends(get_db)):
    """Check the email before sending anything and say clearly why a code cannot be sent."""
    _otp_limits(request, 'reset', data.email)
    user = _find_user(db, data.email)
    if not user:
        raise HTTPException(404, detail={'code': 'ACCOUNT_NOT_FOUND',
                                         'message': 'No EnergiQ account uses this email address. Check the spelling, '
                                                    'or create a new account.'})
    if user.role != 'USER':
        raise HTTPException(403, detail={'code': 'ADMIN_ACCOUNT',
                                         'message': 'The administrator password is managed in the server configuration '
                                                    'and cannot be reset here.'})
    if user.status == ACCOUNT_DEACTIVATED:
        raise HTTPException(409, detail={'code': 'ACCOUNT_DEACTIVATED',
                                         'message': 'This account has been deactivated. Restore the account instead; '
                                                    'you will choose a new password as part of restoring it.'})
    if user.status == ACCOUNT_INACTIVE:
        raise HTTPException(403, detail={'code': 'ACCOUNT_SUSPENDED',
                                         'message': 'This account was suspended by an administrator, so its password cannot be reset. '
                                                    f'Please contact EnergiQ support at {settings.support_contact}.'})
    if not otp_service.issue_code(db, user, OTP_PASSWORD_RESET):
        raise HTTPException(429, detail={'code': 'RATE_LIMITED',
                                         'message': 'A code was sent to this email very recently. Check your inbox (and spam folder), '
                                                    'or wait a minute before requesting another.'})
    return {'message': f'A 6-digit code has been sent to {user.email}. It expires in 10 minutes.'}


@router.post('/password-reset/verify')
def password_reset_verify(data: schemas.OtpVerifyIn, request: Request, db: Session = Depends(get_db)):
    enforce(f'otp-verify:{client_ip(request)}', 20, 900, 'Too many verification attempts. Please wait and try again.')
    user = _find_user(db, data.email)
    if user and (user.role != 'USER' or user.status != ACCOUNT_ACTIVE):
        user = None
    token = otp_service.verify_code(db, user, OTP_PASSWORD_RESET, data.otp)
    return {'reset_token': token, 'message': 'Code verified. Choose a new password.'}


@router.post('/password-reset/complete')
def password_reset_complete(data: schemas.PasswordResetCompleteIn, response: Response, background: BackgroundTasks,
                            db: Session = Depends(get_db)):
    row = otp_service.consume_action_token(db, data.reset_token, OTP_PASSWORD_RESET)
    user = db.get(models.User, row.user_id)
    if not user or user.status != ACCOUNT_ACTIVE:
        db.rollback()
        raise HTTPException(400, detail={'code': 'OTP_SESSION_EXPIRED', 'message': 'This verification has expired. Please request a new code.'})
    user.password_hash = hash_password(data.new_password)
    revoke_user_sessions(db, user.id)  # sign out every device that used the old password
    db.commit()
    clear_session_cookies(response)
    background.add_task(notifications.send_password_changed, user.email, user.full_name, True)
    return {'message': 'Your password has been reset. Sign in with your new password.'}


# ----------------------------------------------------------------- account restoration

@router.post('/restore/request')
def restore_request(data: schemas.EmailIn, request: Request, db: Session = Depends(get_db)):
    """Check the email before sending anything and say clearly why a code cannot be sent."""
    _otp_limits(request, 'restore', data.email)
    user = _find_user(db, data.email)
    if not user:
        raise HTTPException(404, detail={'code': 'ACCOUNT_NOT_FOUND',
                                         'message': 'No EnergiQ account uses this email address. Check the spelling, '
                                                    'or create a new account.'})
    if user.role != 'USER' or user.status == ACCOUNT_ACTIVE:
        raise HTTPException(409, detail={'code': 'ACCOUNT_ACTIVE',
                                         'message': 'This account is already active. Sign in, or use Forgot password '
                                                    'if you cannot remember your password.'})
    if user.status == ACCOUNT_INACTIVE:
        raise HTTPException(403, detail={'code': 'ACCOUNT_SUSPENDED',
                                         'message': 'This account was suspended by an administrator and cannot be restored here. '
                                                    f'Please contact EnergiQ support at {settings.support_contact}.'})
    if not otp_service.issue_code(db, user, OTP_ACCOUNT_RESTORE):
        raise HTTPException(429, detail={'code': 'RATE_LIMITED',
                                         'message': 'A code was sent to this email very recently. Check your inbox (and spam folder), '
                                                    'or wait a minute before requesting another.'})
    return {'message': f'A 6-digit code has been sent to {user.email}. It expires in 10 minutes.'}


@router.post('/restore/verify')
def restore_verify(data: schemas.OtpVerifyIn, request: Request, db: Session = Depends(get_db)):
    enforce(f'otp-verify:{client_ip(request)}', 20, 900, 'Too many verification attempts. Please wait and try again.')
    user = _find_user(db, data.email)
    if user and (user.role != 'USER' or user.status != ACCOUNT_DEACTIVATED):
        user = None
    token = otp_service.verify_code(db, user, OTP_ACCOUNT_RESTORE, data.otp)
    return {'restore_token': token, 'message': 'Code verified. Choose a password to finish restoring your account.'}


@router.post('/restore/complete')
def restore_complete(data: schemas.RestoreCompleteIn, response: Response, background: BackgroundTasks,
                     db: Session = Depends(get_db)):
    row = otp_service.consume_action_token(db, data.restore_token, OTP_ACCOUNT_RESTORE)
    user = db.query(models.User).filter(models.User.id == row.user_id).with_for_update().first()
    # Only owner-deactivated accounts can be restored here; an administrator suspension cannot be bypassed.
    if not user or user.status != ACCOUNT_DEACTIVATED:
        db.rollback()
        raise HTTPException(400, detail={'code': 'NOT_RESTORABLE', 'message': 'This account cannot be restored.'})
    user.status = ACCOUNT_ACTIVE
    user.deleted_at = None
    user.password_hash = hash_password(data.new_password)
    revoke_user_sessions(db, user.id)
    access, refresh, _ = create_session(user, db)
    db.commit()
    set_session_cookies(response, access, refresh)
    payload = me_payload(db, user)
    payload['message'] = 'Welcome back! Your account, buildings and bill history have been restored.'
    background.add_task(notifications.send_account_restored, user.email, user.full_name)
    return payload
