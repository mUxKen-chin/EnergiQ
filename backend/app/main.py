"""EnergiQ API application: middleware, error handling and router registration."""
import logging
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import models, schemas
from .config import settings
from .database import get_db
from .routers import admin, auth, buildings, retrieval
from .security import current_user
from .serializers import user_payload
from .services.ingestion import recover_interrupted_jobs
from .services.portal_sessions import portal_sessions

logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(name)s: %(message)s')
log = logging.getLogger('energiq')

CSRF_HEADER = 'x-requested-with'
CSRF_VALUE = 'EnergiQ'


@asynccontextmanager
async def lifespan(_app: FastAPI):
    try:
        interrupted = recover_interrupted_jobs()
        if interrupted:
            log.info('Marked %s interrupted retrieval job(s) as failed.', interrupted)
    except OperationalError:
        log.error('Database is not reachable at startup. Check DATABASE_URL and that PostgreSQL is running.')
    yield
    portal_sessions.shutdown()  # close any open portal browser sessions


app = FastAPI(title='EnergiQ API', version='1.1.0', lifespan=lifespan,
              description='Electricity bill management for LESCO and FESCO consumers.')

app.add_middleware(
    CORSMiddleware, allow_origins=settings.allowed_origins, allow_credentials=True,
    allow_methods=['GET', 'POST', 'PATCH', 'DELETE', 'OPTIONS'],
    allow_headers=['Content-Type', 'X-Requested-With'], expose_headers=['Content-Disposition', 'Retry-After'],
)


def _origin_of(value: str | None) -> str | None:
    if not value:
        return None
    parts = urlsplit(value)
    return f'{parts.scheme}://{parts.netloc}' if parts.scheme and parts.netloc else None


@app.middleware('http')
async def csrf_and_security_headers(request: Request, call_next):
    """CSRF defence for cookie-authenticated requests.

    State-changing requests must come from an allowed origin (or the API's own origin, e.g.
    Swagger UI) *and* carry the ``X-Requested-With: EnergiQ`` header. A cross-site form cannot
    set custom headers, and a cross-origin script cannot send them without passing CORS.
    SameSite=Lax cookies provide a further layer.
    """
    if request.method in {'POST', 'PUT', 'PATCH', 'DELETE'} and request.url.path.startswith('/api/'):
        own_origin = f'{request.url.scheme}://{request.url.netloc}'
        allowed = set(settings.allowed_origins) | {own_origin}
        origin = _origin_of(request.headers.get('origin')) or _origin_of(request.headers.get('referer'))
        has_header = request.headers.get(CSRF_HEADER) == CSRF_VALUE
        if origin is not None and origin not in allowed:
            return JSONResponse(status_code=403, content={'detail': {'code': 'CSRF_REJECTED', 'message': 'Cross-site request rejected.'}})
        if origin != own_origin and not has_header:
            return JSONResponse(status_code=403, content={'detail': {'code': 'CSRF_REJECTED', 'message': 'Request rejected: missing client header.'}})
    response = await call_next(request)
    response.headers.setdefault('X-Content-Type-Options', 'nosniff')
    response.headers.setdefault('X-Frame-Options', 'DENY')
    response.headers.setdefault('Referrer-Policy', 'same-origin')
    if request.url.path.startswith('/api/'):
        response.headers.setdefault('Cache-Control', 'no-store')
    return response


# ----------------------------------------------------------------- consistent errors
# Every error body has the shape {"detail": {"code": str, "message": str}} (validation errors
# also include "fields"), and internal details such as stack traces never reach the client.

@app.exception_handler(StarletteHTTPException)
async def http_error(_request: Request, exc: StarletteHTTPException):
    detail = exc.detail
    if not isinstance(detail, dict):
        detail = {'code': {401: 'NOT_AUTHENTICATED', 403: 'FORBIDDEN', 404: 'NOT_FOUND', 405: 'NOT_ALLOWED'}.get(exc.status_code, 'ERROR'),
                  'message': str(detail) if detail else 'The request could not be completed.'}
    return JSONResponse(status_code=exc.status_code, content={'detail': detail}, headers=getattr(exc, 'headers', None))


@app.exception_handler(RequestValidationError)
async def validation_error(_request: Request, exc: RequestValidationError):
    fields = {}
    for error in exc.errors():
        location = [str(x) for x in error.get('loc', []) if x not in ('body', 'query', 'path')]
        message = str(error.get('msg', 'Invalid value.')).removeprefix('Value error, ')
        if error.get('type') == 'value_error.email' or 'email' in location and 'valid email' in message:
            message = 'Enter a valid email address.'
        if error.get('type') == 'missing':
            message = 'This field is required.'
        fields.setdefault('.'.join(location) or 'request', message)
    first = next(iter(fields.values()), 'Some of the information provided is not valid.')
    return JSONResponse(status_code=422, content={'detail': {'code': 'VALIDATION_ERROR', 'message': first, 'fields': fields}})


@app.exception_handler(OperationalError)
async def database_unavailable(_request: Request, exc: OperationalError):
    log.error('Database error: %s', str(exc).splitlines()[0][:200])
    return JSONResponse(status_code=503, content={'detail': {'code': 'DATABASE_UNAVAILABLE',
                                                             'message': 'The service is temporarily unavailable. Please try again shortly.'}})


@app.exception_handler(Exception)
async def unexpected_error(request: Request, exc: Exception):
    log.exception('Unhandled error on %s %s', request.method, request.url.path)
    response = JSONResponse(status_code=500, content={'detail': {'code': 'SERVER_ERROR', 'message': 'An unexpected error occurred. Please try again.'}})
    # Unhandled errors are answered outside the CORS middleware; add its headers so the browser
    # shows this message instead of a generic "cannot reach the server" error.
    origin = request.headers.get('origin')
    if origin in settings.allowed_origins:
        response.headers['Access-Control-Allow-Origin'] = origin
        response.headers['Access-Control-Allow-Credentials'] = 'true'
        response.headers['Vary'] = 'Origin'
    return response


# ----------------------------------------------------------------- routes

@app.get('/health', tags=['system'])
def health():
    return {'status': 'ok', 'service': 'EnergiQ API'}


@app.get('/api/support', tags=['system'])
def support():
    from .services.notifications import SUSPENSION_REASON
    return {'email': settings.support_contacts[0], 'emails': settings.support_contacts, 'suspension_reason': SUSPENSION_REASON}


@app.get('/api/users/me', tags=['users'])
def get_profile(user: models.User = Depends(current_user)):
    return user_payload(user)


@app.patch('/api/users/me', tags=['users'])
def patch_profile(data: schemas.ProfilePatch, user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    user.full_name = data.full_name
    db.commit()
    db.refresh(user)
    return user_payload(user)


app.include_router(auth.router)
app.include_router(buildings.router)
app.include_router(retrieval.router)
app.include_router(admin.router)

