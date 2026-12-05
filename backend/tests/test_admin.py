"""Administrative workflow: status changes, logging and restrictions."""
from app import models
from conftest import PASSWORD, create_admin, db_session, login, make_client, register


def _admin():
    create_admin()
    c = make_client()
    assert login(c, 'admin@example.com').status_code == 200
    return c


def test_admin_suspend_and_reactivate_with_logging(client, outbox):
    user = register(client, email='victim@example.com')['user']
    admin = _admin()
    r = admin.patch(f"/api/admin/users/{user['id']}/status", json={'status': 'INACTIVE'})
    assert r.status_code == 200 and r.json()['status'] == 'INACTIVE'
    assert client.get('/api/auth/me').status_code == 401  # suspended sessions are revoked
    assert login(make_client(), 'victim@example.com').status_code == 401
    assert admin.patch(f"/api/admin/users/{user['id']}/status", json={'status': 'INACTIVE'}).status_code == 409
    assert admin.patch(f"/api/admin/users/{user['id']}/status", json={'status': 'ACTIVE'}).status_code == 200
    assert login(make_client(), 'victim@example.com').status_code == 200
    subjects = outbox.subjects('victim@example.com')
    assert subjects[-2:] == ['Your EnergiQ account has been suspended', 'Your EnergiQ account is active again']
    suspended_mail = next(m for m in outbox if m['subject'] == 'Your EnergiQ account has been suspended')
    assert 'Reason: Your account was found to be in breach' in suspended_mail['text']
    assert 'support at noreply@test' in suspended_mail['text']
    logs = admin.get('/api/admin/activity-logs').json()
    assert [x['action_type'] for x in logs[:2]] == ['USER_REACTIVATED', 'USER_SUSPENDED']
    assert logs[0]['administrator_email'] == 'admin@example.com' and logs[0]['target_entity_id'] == str(user['id'])
    assert all(PASSWORD not in x['description'] for x in logs)


def test_admin_cannot_set_or_lift_deactivated(client):
    user = register(client, email='owner@example.com')['user']
    admin = _admin()
    assert admin.patch(f"/api/admin/users/{user['id']}/status", json={'status': 'DEACTIVATED'}).status_code == 422
    client.post('/api/auth/deactivate', json={'password': PASSWORD})
    r = admin.patch(f"/api/admin/users/{user['id']}/status", json={'status': 'ACTIVE'})
    assert r.status_code == 409
    assert admin.post(f"/api/admin/users/{user['id']}/send-restoration-email").status_code == 200


def test_restoration_email_only_for_deactivated(client):
    user = register(client, email='active@example.com')['user']
    admin = _admin()
    assert admin.post(f"/api/admin/users/{user['id']}/send-restoration-email").status_code == 409


def test_admin_cannot_target_admin_accounts(client):
    admin = _admin()
    db = db_session()
    admin_id = db.query(models.User).filter_by(role='ADMIN').one().id
    db.close()
    assert admin.patch(f'/api/admin/users/{admin_id}/status', json={'status': 'INACTIVE'}).status_code == 404
    assert admin.delete(f'/api/admin/users/{admin_id}').status_code == 405


def test_admin_dashboard_counts_and_search(client):
    register(client, email='one@example.com', name='Alpha One')
    with make_client() as c:
        register(c, email='two@example.com', name='Beta Two')
        c.post('/api/auth/deactivate', json={'password': PASSWORD, 'rating': 2})
    admin = _admin()
    stats = admin.get('/api/admin/dashboard').json()
    assert (stats['total_users'], stats['active_users'], stats['deactivated_users']) == (2, 1, 1)
    assert stats['deactivation_feedback_count'] == 1 and stats['average_deactivation_rating'] == 2.0
    found = admin.get('/api/admin/users', params={'q': 'beta'}).json()
    assert [u['email'] for u in found] == ['two@example.com']
    assert admin.get('/api/admin/users', params={'q': '%'}).json() == []  # wildcards are escaped
    assert len(admin.get('/api/admin/users', params={'status': 'DEACTIVATED'}).json()) == 1
    status = admin.get('/api/admin/system-status').json()
    assert status['database']['ok'] and status['database']['migration'] == '0003_integrity_and_recovery'
