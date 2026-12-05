"""Regression tests added during the final code audit, plus coverage gaps found in that audit."""
from datetime import date
from decimal import Decimal

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext

from app import models
from app.database import Base, engine
from app.services.bills import ExtractedBill, ProviderError
from app.services.ingestion import recover_interrupted_jobs, store_extracted_bill
from app.services.ratelimit import RateLimiter
from conftest import FESCO_ID, PASSWORD, add_building, create_admin, db_session, login, make_client, register


# ----------------------------------------------------------------- fixes made in the audit

def test_failed_login_errors_are_new_instances():
    from app.routers.auth import invalid_login
    from app.services.otp import invalid_code
    assert invalid_login() is not invalid_login()
    assert invalid_code() is not invalid_code()


def test_rate_limiter_forgets_idle_keys():
    limiter = RateLimiter()
    limiter.PRUNE_EVERY = 5
    for i in range(4):
        limiter.hit(f'old-{i}', 10, 60)
    for bucket in limiter._hits.values():  # pretend these hits are older than the longest window
        bucket[0] -= limiter.MAX_WINDOW_SECONDS + 1
    limiter.hit('new', 10, 60)  # 5th hit triggers a sweep
    assert list(limiter._hits) == ['new']


def test_concurrent_registration_returns_409(client, monkeypatch):
    register(client, email='race@example.com')
    from app.routers import auth
    monkeypatch.setattr(auth, '_find_user', lambda db, email: None)  # simulate the other request's check passing
    with make_client() as other:
        r = other.post('/api/auth/register', json={'full_name': 'Racer', 'email': 'race@example.com', 'password': PASSWORD})
    assert r.status_code == 409 and r.json()['detail']['code'] == 'EMAIL_IN_USE'


def test_unexpected_errors_keep_cors_headers(monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app
    from app.routers import buildings

    def boom(*_args):
        raise RuntimeError('simulated failure')

    with TestClient(app, base_url='http://testserver', headers={'X-Requested-With': 'EnergiQ'}, raise_server_exceptions=False) as c:
        register(c, email='err@example.com')
        monkeypatch.setattr(buildings, 'building_summary', boom)
        add = add_building(c, 'FESCO', customer_id='9876543210')
        assert add.status_code == 201
        r = c.get('/api/dashboard/overview', headers={'Origin': 'http://localhost:3000'})
    assert r.status_code == 500 and r.json()['detail']['code'] == 'SERVER_ERROR'
    assert r.headers['access-control-allow-origin'] == 'http://localhost:3000'
    assert 'simulated failure' not in r.text  # internal details are never returned


def test_models_match_migrations():
    """The SQLAlchemy models and the migrated schema must not drift apart."""
    with engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    assert diff == []


# ----------------------------------------------------------------- coverage gaps

def test_profile_update_and_wrong_current_password(client):
    register(client, email='p@example.com')
    r = client.patch('/api/users/me', json={'full_name': '  New   Name '})
    assert r.status_code == 200 and r.json()['full_name'] == 'New Name'
    assert client.patch('/api/users/me', json={'full_name': 'x'}).status_code == 422
    wrong = client.post('/api/auth/change-password', json={'current_password': 'Wrong!Pass1', 'new_password': 'N3w!Password', 'confirm_password': 'N3w!Password'})
    assert wrong.status_code == 400 and wrong.json()['detail']['code'] == 'WRONG_PASSWORD'
    same = client.post('/api/auth/change-password', json={'current_password': PASSWORD, 'new_password': PASSWORD, 'confirm_password': PASSWORD})
    assert same.status_code == 400 and same.json()['detail']['code'] == 'SAME_PASSWORD'
    assert client.get('/api/auth/me').status_code == 200  # failed attempts do not sign the user out


def test_deactivation_requires_correct_password(client):
    register(client, email='d2@example.com')
    r = client.post('/api/auth/deactivate', json={'password': 'Wrong!Pass1'})
    assert r.status_code == 400 and client.get('/api/auth/me').json()['user']['status'] == 'ACTIVE'


def test_delete_building_removes_its_bills_only(client, portal):
    register(client)
    portal.error = ProviderError('down', 'PORTAL_UNAVAILABLE')
    keep = add_building(client, 'LESCO', customer_id='7654321', name='Keep').json()['id']
    drop = add_building(client, 'FESCO', customer_id='9876543210', name='Drop').json()['id']
    db = db_session()
    for bid, cid, prov in ((keep, '7654321', 'LESCO'), (drop, '9876543210', 'FESCO')):
        store_extracted_bill(db, db.get(models.Building, bid), ExtractedBill(prov, cid, date(2026, 10, 1), 100, Decimal('5000')), 'PDF_UPLOAD')
    db.commit()
    db.close()
    assert client.delete(f'/api/buildings/{drop}').status_code == 200
    db = db_session()
    assert db.query(models.Building).count() == 1
    assert {b.building_id for b in db.query(models.Bill).all()} == {keep}
    assert db.query(models.BillRetrievalAttempt).filter_by(building_id=drop).count() == 0
    db.close()


def test_upload_size_limit(client, portal, monkeypatch):
    register(client)
    portal.error = ProviderError('down', 'PORTAL_UNAVAILABLE')
    bid = add_building(client, 'LESCO', customer_id='7654321').json()['id']
    from app.routers import buildings
    monkeypatch.setattr(buildings.settings, 'upload_max_mb', 0)
    r = client.post(f'/api/buildings/{bid}/upload-bill', files={'file': ('b.pdf', b'%PDF-1.4 data', 'application/pdf')})
    assert r.status_code == 413


def test_leftover_running_states_are_cleared_at_startup(client, portal):
    """Rows left PENDING/RUNNING by the former background jobs are reset when the API starts."""
    register(client)
    portal.error = ProviderError('down', 'PORTAL_UNAVAILABLE')
    bid = add_building(client, 'FESCO', customer_id='9876543210').json()['id']
    db = db_session()
    db.query(models.Building).filter_by(id=bid).update({'retrieval_status': 'RUNNING'})
    db.commit()
    db.close()
    assert recover_interrupted_jobs() == 1
    assert client.get(f'/api/buildings/{bid}').json()['retrieval']['status'] == 'FAILED'


def test_full_bill_upgrades_history_row(client, portal):
    register(client)
    portal.error = ProviderError('down', 'PORTAL_UNAVAILABLE')
    bid = add_building(client, 'LESCO', customer_id='7654321').json()['id']
    db = db_session()
    building = db.get(models.Building, bid)
    store_extracted_bill(db, building, ExtractedBill('LESCO', '7654321', date(2026, 10, 1), 264, Decimal('13139'),
                         history=[{'billing_month': date(2026, 9, 1), 'units_consumed': 476, 'payable_amount': Decimal('26559')}]), 'PDF_UPLOAD')
    db.commit()
    store_extracted_bill(db, building, ExtractedBill('LESCO', '7654321', date(2026, 9, 1), 476, Decimal('26559'), Decimal('25000'),
                         due_date=date(2026, 10, 12)), 'PDF_UPLOAD')
    db.commit()
    rows = {b.billing_month: b for b in db.query(models.Bill).filter_by(building_id=bid)}
    assert len(rows) == 2 and rows[date(2026, 9, 1)].record_type == 'BILL' and rows[date(2026, 9, 1)].due_date == date(2026, 10, 12)
    db.close()


def test_empty_states_have_no_fabricated_values(client):
    register(client)
    overview = client.get('/api/dashboard/overview').json()
    assert overview['buildings'] == [] and overview['totals'] == {'buildings': 0, 'latest_amount_all_buildings': None, 'bill_records': 0}
    assert client.get('/api/notifications').json() == []
    me = client.get('/api/auth/me').json()
    assert me['buildings'] == []


def test_notifications_and_admin_building_registry(client, portal):
    register(client, email='owner2@example.com')
    portal.error = ProviderError('The FESCO bill portal could not be reached.', 'PORTAL_UNAVAILABLE')
    add_building(client, 'FESCO', customer_id='9876543210', name='Office')
    notes = client.get('/api/notifications').json()
    assert notes[0]['building_name'] == 'Office' and notes[0]['status'] == 'FAILED'
    create_admin()
    with make_client() as admin:
        login(admin, 'admin@example.com')
        rows = admin.get('/api/admin/buildings').json()
        assert rows[0]['customer_id_masked'].endswith('3210') and '9876543210' not in str(rows)
        assert rows[0]['owner_email'] == 'owner2@example.com'


@pytest.mark.parametrize('path', ['/api/bills/abc', '/api/buildings/abc'])
def test_invalid_ids_are_validation_errors(client, path):
    register(client)
    r = client.get(path)
    assert r.status_code == 422 and r.json()['detail']['code'] == 'VALIDATION_ERROR'


def test_placeholder_or_real_ids_never_hit_portal_in_tests(portal):
    # The test suite replaces the portal session manager entirely; nothing here may reach the real PITC portal.
    from app.routers import retrieval
    assert retrieval.portal_sessions is portal
    assert FESCO_ID.isdigit()
