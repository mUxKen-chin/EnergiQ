"""Email one-time-code workflow shared by password reset and account restoration.

Flow: request -> (email with 6-digit code) -> verify code -> short-lived action token -> complete.

* Codes come from ``secrets`` and are stored only as an HMAC bound to the user and purpose,
  so a password-reset code can never restore an account (and vice versa).
* A code expires after 10 minutes, allows 5 verification attempts and is single use.
* Requesting a new code invalidates earlier codes of the same purpose.
* Resends are limited by a 60-second cooldown and a maximum per hour.
* Successful verification yields a random action token (10 minutes, single use) that is
  required to finish the flow; the code itself cannot be replayed.
"""
import hmac
import secrets
from datetime import timedelta
from hashlib import sha256

from fastapi import HTTPException
from sqlalchemy.orm import Session

from ..config import settings
from ..models import EmailOTP, User
from ..security import as_utc, token_hash, utcnow
from .email import EmailDeliveryError, EmailNotConfigured, otp_email_text, send_email

OTP_TTL_MINUTES = 10
ACTION_TOKEN_TTL_MINUTES = 10
MAX_ATTEMPTS = 5
RESEND_COOLDOWN_SECONDS = 60
MAX_CODES_PER_HOUR = 5

PURPOSE_LABELS = {
    'PASSWORD_RESET': ('password reset', 'reset-password'),
    'ACCOUNT_RESTORE': ('account restoration', 'restore-account'),
}

def invalid_code() -> HTTPException:
    # A new instance per raise (a shared exception object would accumulate tracebacks).
    return HTTPException(400, detail={'code': 'OTP_INVALID', 'message': 'The code is incorrect or has expired.'})


def otp_digest(user_id: int, purpose: str, otp: str) -> str:
    message = f'{purpose}:{user_id}:{otp}'.encode('utf-8')
    return hmac.new(settings.secret_key.encode('utf-8'), message, sha256).hexdigest()


def _active_codes(db: Session, user_id: int, purpose: str):
    return db.query(EmailOTP).filter(
        EmailOTP.user_id == user_id, EmailOTP.purpose == purpose, EmailOTP.consumed_at.is_(None)
    )


def issue_code(db: Session, user: User, purpose: str) -> bool:
    """Create and email a code. Returns False when throttled (nothing is sent).

    Raises HTTP 503 when email cannot be delivered; the stored code is removed in that case.
    """
    if not settings.smtp_configured:
        raise HTTPException(503, detail={'code': 'EMAIL_NOT_CONFIGURED',
                                         'message': 'Email delivery is not configured on this server. Please contact the administrator.'})
    now = utcnow()
    recent = db.query(EmailOTP).filter(
        EmailOTP.user_id == user.id, EmailOTP.purpose == purpose,
        EmailOTP.created_at > now - timedelta(hours=1),
    ).order_by(EmailOTP.created_at.desc()).all()
    if recent and now - as_utc(recent[0].created_at) < timedelta(seconds=RESEND_COOLDOWN_SECONDS):
        return False
    if len(recent) >= MAX_CODES_PER_HOUR:
        return False

    _active_codes(db, user.id, purpose).update({EmailOTP.consumed_at: now}, synchronize_session=False)
    otp = f'{secrets.randbelow(1_000_000):06d}'
    row = EmailOTP(user_id=user.id, purpose=purpose, otp_hash=otp_digest(user.id, purpose, otp),
                   expires_at=now + timedelta(minutes=OTP_TTL_MINUTES), attempts=0, created_at=now)
    db.add(row)
    db.commit()

    label, route = PURPOSE_LABELS[purpose]
    link = f"{settings.frontend_url.rstrip('/')}/{route}"
    try:
        send_email(user.email, f'Your EnergiQ {label} code', otp_email_text(label, otp, OTP_TTL_MINUTES, link))
    except EmailNotConfigured:
        db.delete(row)
        db.commit()
        raise HTTPException(503, detail={'code': 'EMAIL_NOT_CONFIGURED',
                                         'message': 'Email delivery is not configured on this server. Please contact the administrator.'})
    except EmailDeliveryError:
        db.delete(row)
        db.commit()
        raise HTTPException(503, detail={'code': 'EMAIL_FAILED',
                                         'message': 'We could not send the email right now. No code was issued. Please try again later.'})
    return True


def verify_code(db: Session, user: User | None, purpose: str, otp: str) -> str:
    """Check a code and return a single-use action token."""
    if user is None:
        raise invalid_code()
    row = _active_codes(db, user.id, purpose).filter(EmailOTP.verified_at.is_(None)) \
        .order_by(EmailOTP.created_at.desc()).with_for_update().first()
    now = utcnow()
    if not row or as_utc(row.expires_at) <= now:
        raise invalid_code()
    if row.attempts >= MAX_ATTEMPTS:
        row.consumed_at = now
        db.commit()
        raise HTTPException(400, detail={'code': 'OTP_LOCKED', 'message': 'Too many incorrect attempts. Request a new code.'})
    row.attempts += 1
    if not hmac.compare_digest(row.otp_hash, otp_digest(user.id, purpose, otp)):
        if row.attempts >= MAX_ATTEMPTS:
            row.consumed_at = now
            db.commit()
            raise HTTPException(400, detail={'code': 'OTP_LOCKED', 'message': 'Too many incorrect attempts. Request a new code.'})
        db.commit()
        remaining = MAX_ATTEMPTS - row.attempts
        raise HTTPException(400, detail={'code': 'OTP_INVALID',
                                         'message': f'The code is incorrect or has expired. {remaining} attempt(s) remaining.'})
    action_token = secrets.token_urlsafe(32)
    row.verified_at = now
    row.action_token_hash = token_hash(action_token)
    row.action_token_expires_at = now + timedelta(minutes=ACTION_TOKEN_TTL_MINUTES)
    db.commit()
    return action_token


def consume_action_token(db: Session, action_token: str, purpose: str) -> EmailOTP:
    """Mark the verified request as used. The caller must commit together with its own changes."""
    row = db.query(EmailOTP).filter(
        EmailOTP.action_token_hash == token_hash(action_token), EmailOTP.purpose == purpose,
        EmailOTP.consumed_at.is_(None), EmailOTP.verified_at.is_not(None),
    ).with_for_update().first()
    if not row or as_utc(row.action_token_expires_at) <= utcnow():
        raise HTTPException(400, detail={'code': 'OTP_SESSION_EXPIRED',
                                         'message': 'This verification has expired. Please request a new code.'})
    row.consumed_at = utcnow()
    return row
