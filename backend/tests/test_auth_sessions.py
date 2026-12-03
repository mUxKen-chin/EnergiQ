"""Module 1: JWT authentication, sessions, CSRF and role authorisation."""
from datetime import datetime, timedelta, timezone

import jwt

from app import models
from app.config import settings
from app.security import ACCESS_COOKIE, REFRESH_COOKIE, AUDIENCE, ISSUER
from conftest import PASSWORD, add_building, create_admin, db_session, login, make_client, register


def test_register_creates_user_and_session(client):
    body = register(client, email='New.User@Example.com')
    assert body['user']['role'] == 'user' and body['user']['email'] == 'new.user@example.com'
    assert ACCESS_COOKIE in client.cookies and REFRESH_COOKIE in client.cookies
    me = client.get('/api/auth/me')
    assert me.status_code == 200 and me.json()['user']['email'] == 'new.user@example.com'


def test_register_rejects_weak_password_and_duplicate(client):
    r = client.post('/api/auth/register', json={'full_name': 'A B', 'email': 'a@example.com', 'password': 'password'})
    assert r.status_code == 422 and 'number' in r.json()['detail']['message']
    register(client, email='dup@example.com')
    with make_client() as other:
        r = other.post('/api/auth/register', json={'full_name': 'A B', 'email': 'DUP@example.com', 'password': PASSWORD})
    assert r.status_code == 409 and r.json()['detail']['code'] == 'EMAIL_IN_USE'


def test_registration_cannot_create_admin(client):
    r = client.post('/api/auth/register', json={'full_name': 'Eve', 'email': 'eve@example.com', 'password': PASSWORD, 'role': 'ADMIN'})
    assert r.status_code == 200 and r.json()['user']['role'] == 'user'


def test_login_success_and_generic_failures(client):
    register(client, email='u@example.com')
    client.cookies.clear()
    assert login(client, 'u@example.com').status_code == 200
    wrong = login(client, 'u@example.com', 'Wrong!Pass1')
    missing = login(client, 'nobody@example.com')
    assert wrong.status_code == missing.status_code == 401
    assert wrong.json() == missing.json()


def test_inactive_and_deactivated_accounts_get_generic_error(client):
    register(client, email='s@example.com')
    db = db_session()
    user = db.query(models.User).filter_by(email='s@example.com').one()
    expected = login(make_client(), 'nobody@example.com').json()
    for status in ('INACTIVE', 'DEACTIVATED'):
        user.status = status
        db.commit()
        r = login(make_client(), 's@example.com')
        assert r.status_code == 401 and r.json() == expected
        assert db.get(models.User, user.id).status == status  # login never reactivates
    db.close()


def test_session_survives_refresh_and_rotates_tokens(client):
    register(client, email='r@example.com')
    old_refresh = client.cookies.get(REFRESH_COOKIE)
    r = client.post('/api/auth/refresh')
    assert r.status_code == 200
    assert client.cookies.get(REFRESH_COOKIE) != old_refresh
    assert client.get('/api/auth/me').status_code == 200


def test_concurrent_refresh_grace_and_reuse_detection(client):
    register(client, email='g@example.com')
    old_refresh = client.cookies.get(REFRESH_COOKIE)
    assert client.post('/api/auth/refresh').status_code == 200
    # A second tab presenting the just-rotated token inside the grace window is accepted
    with make_client() as tab:
        tab.cookies.set(REFRESH_COOKIE, old_refresh, path='/api/auth')
        r = tab.post('/api/auth/refresh')
        assert r.status_code == 200
        assert 'energiq_refresh=' not in r.headers.get('set-cookie', '')
    # ...but replaying it after the grace window revokes the whole session
    db = db_session()
    row = db.query(models.AuthSession).one()
    row.rotated_at = datetime.now(timezone.utc) - timedelta(minutes=5)
    db.commit()
    with make_client() as attacker:
        attacker.cookies.set(REFRESH_COOKIE, old_refresh, path='/api/auth')
        assert attacker.post('/api/auth/refresh').status_code == 401
    db.refresh(row)
    assert row.revoked_at is not None
    assert client.get('/api/auth/me').status_code == 401
    db.close()


def test_tokens_are_not_interchangeable_and_tampering_fails(client):
    register(client, email='t@example.com')
    access, refresh = client.cookies.get(ACCESS_COOKIE), client.cookies.get(REFRESH_COOKIE)
    with make_client() as c:
        c.cookies.set(ACCESS_COOKIE, refresh)
        assert c.get('/api/auth/me').status_code == 401
    with make_client() as c:
        c.cookies.set(REFRESH_COOKIE, access, path='/api/auth')
        assert c.post('/api/auth/refresh').status_code == 401
    with make_client() as c:
        c.cookies.set(ACCESS_COOKIE, access[:-3] + ('abc' if not access.endswith('abc') else 'xyz'))
        assert c.get('/api/auth/me').status_code == 401
    forged = jwt.encode({'sub': '1', 'sid': 'x', 'typ': 'access', 'role': 'ADMIN', 'iat': 0, 'exp': 9999999999,
                         'iss': ISSUER, 'aud': AUDIENCE}, 'not-the-secret-key-not-the-secret-key', algorithm='HS256')
    with make_client() as c:
        c.cookies.set(ACCESS_COOKIE, forged)
        assert c.get('/api/auth/me').status_code == 401


def test_expired_access_token_is_rejected(client):
    register(client, email='e@example.com')
    payload = jwt.decode(client.cookies.get(ACCESS_COOKIE), settings.secret_key, algorithms=['HS256'], audience=AUDIENCE)
    payload['exp'] = int((datetime.now(timezone.utc) - timedelta(minutes=1)).timestamp())
    expired = jwt.encode(payload, settings.secret_key, algorithm='HS256')
    with make_client() as c:
        c.cookies.set(ACCESS_COOKIE, expired)
        r = c.get('/api/auth/me')
        assert r.status_code == 401 and r.json()['detail']['code'] == 'SESSION_EXPIRED'


def test_logout_revokes_session(client):
    register(client, email='l@example.com')
    access, refresh = client.cookies.get(ACCESS_COOKIE), client.cookies.get(REFRESH_COOKIE)
    assert client.post('/api/auth/logout').status_code == 200
    with make_client() as c:
        c.cookies.set(ACCESS_COOKIE, access)
        assert c.get('/api/auth/me').status_code == 401
    with make_client() as c:
        c.cookies.set(REFRESH_COOKIE, refresh, path='/api/auth')
        assert c.post('/api/auth/refresh').status_code == 401
    assert client.post('/api/auth/logout').status_code == 200  # idempotent


def test_change_password_invalidates_all_sessions(client):
    register(client, email='cp@example.com')
    with make_client() as second_device:
        assert login(second_device, 'cp@example.com').status_code == 200
        r = client.post('/api/auth/change-password', json={'current_password': PASSWORD, 'new_password': 'N3w!Password',
                                                            'confirm_password': 'N3w!Password'})
        assert r.status_code == 200
        assert second_device.get('/api/auth/me').status_code == 401
    assert login(make_client(), 'cp@example.com').status_code == 401
    assert login(make_client(), 'cp@example.com', 'N3w!Password').status_code == 200


def test_csrf_protection(client):
    register(client, email='c@example.com')
    with make_client() as c:
        c.headers.pop('X-Requested-With')
        assert c.post('/api/auth/login', json={'email': 'c@example.com', 'password': PASSWORD}).status_code == 403
    r = client.post('/api/auth/logout', headers={'Origin': 'https://evil.example'})
    assert r.status_code == 403 and r.json()['detail']['code'] == 'CSRF_REJECTED'
    assert client.get('/api/auth/me').status_code == 200


def test_role_separation_on_backend(client):
    register(client, email='plain@example.com')
    for path in ('/api/admin/dashboard', '/api/admin/users', '/api/admin/buildings', '/api/admin/activity-logs',
                 '/api/admin/system-status'):
        assert client.get(path).status_code == 403, path
    assert client.patch('/api/admin/users/1/status', json={'status': 'INACTIVE'}).status_code == 403
    create_admin()
    with make_client() as admin:
        assert login(admin, 'admin@example.com').json()['user']['role'] == 'admin'
        assert admin.get('/api/admin/dashboard').status_code == 200
        assert admin.get('/api/buildings').status_code == 403
        assert add_building(admin).status_code == 403


def test_unauthenticated_requests_are_rejected():
    with make_client() as anon:
        for path in ('/api/auth/me', '/api/buildings', '/api/dashboard/overview', '/api/bills/1', '/api/admin/users'):
            assert anon.get(path).status_code == 401, path


def test_login_rate_limit(client):
    register(client, email='rl@example.com')
    with make_client() as c:
        codes = [login(c, 'rl@example.com', 'Wrong!Pass1').status_code for _ in range(9)]
    assert codes[:8] == [401] * 8 and codes[8] == 429


def test_suspension_takes_effect_immediately(client):
    register(client, email='susp@example.com')
    db = db_session()
    db.query(models.User).filter_by(email='susp@example.com').update({'status': 'INACTIVE'})
    db.commit()
    db.close()
    assert client.get('/api/auth/me').status_code == 401
    assert client.post('/api/auth/refresh').status_code == 401
