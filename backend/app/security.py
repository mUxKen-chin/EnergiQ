"""Password hashing, JWT sessions and authentication dependencies.

Design
------
* Access token (15 min) and refresh token (7 days) are separate JWTs with a ``typ`` claim,
  an issuer and an audience, so one can never be used in place of the other.
* Both live in HttpOnly cookies. The refresh cookie is scoped to ``/api/auth`` so it is only
  ever sent to the authentication endpoints.
* Every login creates a server-side ``auth_sessions`` row. Access tokens are only accepted
  while that row is active, so logout, password changes and suspensions take effect at once.
* Refresh tokens rotate on every use. The previous token is honoured for a short grace window
  (concurrent refreshes from several tabs); any later reuse revokes the session.
"""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from uuid import uuid4

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHash, VerificationError, VerifyMismatchError
from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from .config import settings
from .constants import ACCOUNT_ACTIVE
from .database import get_db
from .models import AuthSession, User

ACCESS_COOKIE = 'energiq_access'
REFRESH_COOKIE = 'energiq_refresh'
REFRESH_COOKIE_PATH = '/api/auth'
ALGORITHM = 'HS256'
ISSUER = 'energiq-api'
AUDIENCE = 'energiq-web'
REFRESH_GRACE_SECONDS = 30

# argon2-cffi defaults follow RFC 9106 recommendations (Argon2id, 64 MiB, t=3, p=4).
ph = PasswordHasher()
_DUMMY_HASH = ph.hash('energiq-timing-equaliser')


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def as_utc(value: datetime | None) -> datetime | None:
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def hash_password(password: str) -> str:
    return ph.hash(password)


def verify_password(password: str, hashed: str | None) -> bool:
    """Verify a password. When ``hashed`` is None a dummy hash is checked so that
    a missing account takes as long as a wrong password (no timing enumeration)."""
    try:
        return ph.verify(hashed or _DUMMY_HASH, password) and hashed is not None
    except (VerifyMismatchError, VerificationError, InvalidHash):
        return False


def token_hash(token: str) -> str:
    return sha256(token.encode('utf-8')).hexdigest()


def _encode(payload: dict) -> str:
    return jwt.encode({**payload, 'iss': ISSUER, 'aud': AUDIENCE}, settings.secret_key, algorithm=ALGORITHM)


def _issue_tokens(user: User, session_id: str, now: datetime) -> tuple[str, str]:
    access = _encode({
        'sub': str(user.id), 'role': user.role, 'sid': session_id, 'typ': 'access', 'jti': str(uuid4()),
        'iat': now, 'exp': now + timedelta(minutes=settings.access_token_minutes),
    })
    refresh = _encode({
        'sub': str(user.id), 'sid': session_id, 'typ': 'refresh', 'jti': str(uuid4()),
        'iat': now, 'exp': now + timedelta(days=settings.refresh_token_days),
    })
    return access, refresh


def create_session(user: User, db: Session) -> tuple[str, str, AuthSession]:
    now = utcnow()
    session_id = str(uuid4())
    access, refresh = _issue_tokens(user, session_id, now)
    row = AuthSession(
        id=session_id, user_id=user.id, refresh_token_hash=token_hash(refresh), created_at=now,
        expires_at=now + timedelta(days=settings.refresh_token_days), last_used_at=now,
    )
    db.add(row)
    db.flush()
    return access, refresh, row


def decode_token(token: str, expected_type: str, verify_exp: bool = True) -> dict:
    try:
        payload = jwt.decode(
            token, settings.secret_key, algorithms=[ALGORITHM], audience=AUDIENCE, issuer=ISSUER,
            options={'verify_exp': verify_exp, 'require': ['exp', 'iat', 'sub', 'sid', 'typ']},
        )
    except jwt.ExpiredSignatureError:
        raise HTTPException(401, detail={'code': 'SESSION_EXPIRED', 'message': 'Your session has expired. Please sign in again.'})
    except jwt.InvalidTokenError:
        raise HTTPException(401, detail={'code': 'SESSION_INVALID', 'message': 'Your session is not valid. Please sign in again.'})
    if payload.get('typ') != expected_type:
        raise HTTPException(401, detail={'code': 'SESSION_INVALID', 'message': 'Your session is not valid. Please sign in again.'})
    return payload


def rotate_session(token: str, db: Session) -> tuple[User, str, str | None]:
    """Validate a refresh token and rotate it.

    Returns (user, new_access_token, new_refresh_token_or_None). ``None`` means the request
    used the just-rotated token inside the grace window: only a new access token is issued
    and the browser keeps the newer refresh cookie it already has.
    """
    payload = decode_token(token, 'refresh')
    inactive = HTTPException(401, detail={'code': 'SESSION_INVALID', 'message': 'Your session is no longer active. Please sign in again.'})
    try:
        user_id = int(payload['sub'])
        session_id = str(payload['sid'])
    except (KeyError, TypeError, ValueError):
        raise inactive
    row = db.query(AuthSession).filter_by(id=session_id).with_for_update().first()
    user = db.get(User, user_id)
    now = utcnow()
    if (not row or row.user_id != user_id or row.revoked_at is not None or as_utc(row.expires_at) <= now
            or not user or user.status != ACCOUNT_ACTIVE):
        raise inactive
    presented = token_hash(token)
    if presented == row.refresh_token_hash:
        access, refresh = _issue_tokens(user, row.id, now)
        row.previous_refresh_token_hash = row.refresh_token_hash
        row.refresh_token_hash = token_hash(refresh)
        row.rotated_at = now
        row.last_used_at = now
        row.expires_at = now + timedelta(days=settings.refresh_token_days)
        db.commit()
        return user, access, refresh
    rotated_at = as_utc(row.rotated_at)
    if (presented == row.previous_refresh_token_hash and rotated_at
            and now - rotated_at <= timedelta(seconds=REFRESH_GRACE_SECONDS)):
        access, _ = _issue_tokens(user, row.id, now)
        row.last_used_at = now
        db.commit()
        return user, access, None
    # A refresh token that was already rotated is being replayed: assume it was stolen.
    row.revoked_at = now
    db.commit()
    raise inactive


def set_session_cookies(response: Response, access: str, refresh: str | None):
    common = dict(httponly=True, secure=settings.cookie_secure, samesite='lax')
    response.set_cookie(ACCESS_COOKIE, access, max_age=settings.access_token_minutes * 60, path='/', **common)
    if refresh is not None:
        response.set_cookie(REFRESH_COOKIE, refresh, max_age=settings.refresh_token_days * 86400,
                            path=REFRESH_COOKIE_PATH, **common)


def clear_session_cookies(response: Response):
    common = dict(httponly=True, secure=settings.cookie_secure, samesite='lax')
    response.delete_cookie(ACCESS_COOKIE, path='/', **common)
    response.delete_cookie(REFRESH_COOKIE, path=REFRESH_COOKIE_PATH, **common)
    # Remove the cookie written by older builds at path "/".
    response.delete_cookie(REFRESH_COOKIE, path='/', **common)


def revoke_user_sessions(db: Session, user_id: int):
    db.query(AuthSession).filter(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None)).update(
        {AuthSession.revoked_at: utcnow()}, synchronize_session=False
    )


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = request.cookies.get(ACCESS_COOKIE)
    if not token:
        raise HTTPException(401, detail={'code': 'NOT_AUTHENTICATED', 'message': 'Please sign in to continue.'})
    payload = decode_token(token, 'access')
    try:
        user_id = int(payload['sub'])
        session_id = str(payload['sid'])
    except (KeyError, TypeError, ValueError):
        raise HTTPException(401, detail={'code': 'SESSION_INVALID', 'message': 'Your session is not valid. Please sign in again.'})
    session = db.get(AuthSession, session_id)
    if (not session or session.user_id != user_id or session.revoked_at is not None
            or as_utc(session.expires_at) <= utcnow()):
        raise HTTPException(401, detail={'code': 'SESSION_INVALID', 'message': 'Your session is no longer active. Please sign in again.'})
    user = db.get(User, user_id)
    if not user or user.status != ACCOUNT_ACTIVE:
        raise HTTPException(401, detail={'code': 'SESSION_INVALID', 'message': 'Your session is no longer active. Please sign in again.'})
    return user


def admin_user(user: User = Depends(current_user)) -> User:
    if user.role != 'ADMIN':
        raise HTTPException(403, detail={'code': 'FORBIDDEN', 'message': 'Administrator access is required.'})
    return user


def regular_user(user: User = Depends(current_user)) -> User:
    """Building and bill endpoints belong to USER accounts only."""
    if user.role != 'USER':
        raise HTTPException(403, detail={'code': 'FORBIDDEN', 'message': 'This feature is available to user accounts only.'})
    return user
