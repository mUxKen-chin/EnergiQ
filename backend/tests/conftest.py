"""Test configuration.

Tests run against a separate PostgreSQL database (``energiq_test`` on the same server as
DATABASE_URL, or TEST_DATABASE_URL if set). The development database is never touched.
Email delivery and the PITC portal are replaced by in-memory fakes; the sample bill PDFs in
``tests/fixtures/private`` (git-ignored, they contain personal data) are used when present.
"""
import json
import os
import re
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))


def _root_env(key: str) -> str | None:
    env_file = BACKEND.parent / '.env'
    if key in os.environ:
        return os.environ[key]
    if env_file.exists():
        for line in env_file.read_text(encoding='utf-8').splitlines():
            if line.strip().startswith(f'{key}='):
                return line.split('=', 1)[1].strip()
    return None


_base = os.environ.get('TEST_DATABASE_URL') or _root_env('DATABASE_URL').rsplit('/', 1)[0] + '/energiq_test'
if _base.rsplit('/', 1)[-1] == 'energiq_db':
    raise RuntimeError('Refusing to run tests against the development database.')
os.environ['DATABASE_URL'] = _base

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app import models  # noqa: E402
from app.database import SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.security import hash_password  # noqa: E402
from app.services import bills as bills_service  # noqa: E402
from app.services.portal_sessions import PortalResult  # noqa: E402
from app.services import notifications  # noqa: E402
from app.services import otp as otp_service  # noqa: E402
from app.services.ratelimit import limiter  # noqa: E402

FIXTURES = BACKEND / 'tests' / 'fixtures' / 'private'
LESCO_PDF = FIXTURES / 'lesco_sample.pdf'
FESCO_PDF = FIXTURES / 'fesco_sample.pdf'
# The Customer IDs printed on the sample bills are personal data, so they live in the same
# git-ignored folder as the PDFs (sample_ids.json: {"LESCO": "...", "FESCO": "..."}).
# Without that file, placeholder IDs are used and the tests that need the real bills are skipped.
_ids_file = FIXTURES / 'sample_ids.json'
_ids = json.loads(_ids_file.read_text(encoding='utf-8')) if _ids_file.exists() else {}
LESCO_ID = os.environ.get('TEST_LESCO_ID') or _ids.get('LESCO', '0000000')
FESCO_ID = os.environ.get('TEST_FESCO_ID') or _ids.get('FESCO', '0000000000')
PASSWORD = 'Str0ng!Pass'
HEADERS = {'X-Requested-With': 'EnergiQ'}

needs_samples = pytest.mark.skipif(not (LESCO_PDF.exists() and FESCO_PDF.exists()),
                                   reason='Sample bill PDFs are not present in tests/fixtures/private')


@pytest.fixture(scope='session', autouse=True)
def migrated_database():
    cfg = Config(str(BACKEND / 'alembic.ini'))
    cfg.set_main_option('script_location', str(BACKEND / 'migrations'))
    command.upgrade(cfg, 'head')
    yield


@pytest.fixture(autouse=True)
def clean_state():
    with engine.begin() as conn:
        conn.execute(text('TRUNCATE bills, bill_retrieval_attempts, buildings, email_otps, auth_sessions, '
                          'account_deactivation_feedback, admin_activity_logs, users RESTART IDENTITY CASCADE'))
    limiter.reset()
    yield


class Outbox(list):
    def code_mails(self, to: str | None = None):
        return [m for m in self if 'code is:' in m['text'] and (to is None or m['to'] == to)]

    def codes(self, to: str | None = None):
        return [re.search(r'code is: (\d{6})', m['text']).group(1) for m in self.code_mails(to)]

    def subjects(self, to: str | None = None):
        return [m['subject'] for m in self if to is None or m['to'] == to]

    def last_code(self, to: str | None = None):
        codes = self.codes(to)
        return codes[-1] if codes else None


@pytest.fixture(autouse=True)
def outbox(monkeypatch):
    box = Outbox()

    def fake_send(to, subject, text_):
        box.append({'to': to, 'subject': subject, 'text': text_})

    monkeypatch.setattr(otp_service, 'send_email', fake_send)
    monkeypatch.setattr(notifications, 'send_email', fake_send)
    monkeypatch.setattr(otp_service.settings, 'smtp_host', 'smtp.test')
    monkeypatch.setattr(otp_service.settings, 'smtp_from_email', 'noreply@test')
    # Tests must not depend on the support address configured in the developer's .env.
    monkeypatch.setattr(otp_service.settings, 'support_email', '')
    return box


class FakePortal:
    """Stands in for the PITC portal session manager (no Chromium, no picture code).

    ``start`` answers like a portal without a CAPTCHA: it returns the configured PDF for the
    Customer ID straight away, or raises the configured error. Tests of the picture-code steps
    use their own scripted manager (test_interactive_retrieval.py).
    """

    def __init__(self):
        self.pdfs: dict[str, bytes] = {}
        self.error: Exception | None = None
        self.calls = 0

    def start(self, *, user_id, building_id, provider, customer_id, purpose='retrieve', bill_id=None):
        self.calls += 1
        if self.error:
            raise self.error
        if customer_id not in self.pdfs:
            raise bills_service.ProviderError('The portal did not find a bill for this Customer ID.', 'NOT_FOUND')
        return PortalResult(self.pdfs[customer_id])

    def _ended(self, *_args, **_kwargs):
        raise bills_service.ProviderError('This portal session has ended. Please start again.', 'SESSION_EXPIRED')

    describe = submit = refresh = _ended

    def cancel(self, *_args):
        return None


@pytest.fixture(autouse=True)
def portal(monkeypatch):
    fake = FakePortal()
    if LESCO_PDF.exists():
        fake.pdfs[LESCO_ID] = LESCO_PDF.read_bytes()
    if FESCO_PDF.exists():
        fake.pdfs[FESCO_ID] = FESCO_PDF.read_bytes()
    from app.routers import retrieval as retrieval_router
    monkeypatch.setattr(retrieval_router, 'portal_sessions', fake)
    return fake


def make_client() -> TestClient:
    return TestClient(app, base_url='http://testserver', headers=HEADERS)


@pytest.fixture
def client():
    with make_client() as c:
        yield c


def register(c: TestClient, email='user@example.com', name='Test User', password=PASSWORD):
    r = c.post('/api/auth/register', json={'full_name': name, 'email': email, 'password': password})
    assert r.status_code == 200, r.text
    return r.json()


def create_admin(email='admin@example.com', password=PASSWORD) -> int:
    db = SessionLocal()
    try:
        admin = models.User(full_name='Admin', email=email, password_hash=hash_password(password), role='ADMIN', status='ACTIVE')
        db.add(admin)
        db.commit()
        return admin.id
    finally:
        db.close()


def login(c: TestClient, email, password=PASSWORD):
    return c.post('/api/auth/login', json={'email': email, 'password': password})


def add_building(c: TestClient, provider='FESCO', customer_id=None, name='Home', retrieve=True):
    """Register a building and, by default, retrieve its bill through the (fake) portal session."""
    customer_id = customer_id or (FESCO_ID if provider == 'FESCO' else LESCO_ID)
    r = c.post('/api/buildings', json={'building_name': name, 'customer_id': customer_id, 'provider': provider, 'city': 'Faisalabad'})
    if retrieve and r.status_code == 201:
        c.post(f"/api/buildings/{r.json()['id']}/retrieval-session")
    return r


def db_session():
    return SessionLocal()
