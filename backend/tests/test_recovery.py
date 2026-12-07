"""Module 2 (forgot password) and Module 3 (account restoration)."""
from datetime import datetime, timedelta, timezone

from app import models
from app.services import otp as otp_service
from app.services.email import EmailDeliveryError
from conftest import (PASSWORD, add_building, create_admin, db_session, login, make_client, needs_samples,
                      register)

NEW = 'Brand!New9'


def reset_flow(c, email, outbox):
    assert c.post('/api/auth/password-reset/request', json={'email': email}).status_code == 200
    code = outbox.last_code(email)
    r = c.post('/api/auth/password-reset/verify', json={'email': email, 'otp': code})
    assert r.status_code == 200, r.text
    return r.json()['reset_token']


# ----------------------------------------------------------------- forgot password

def test_password_reset_end_to_end(client, outbox):
    register(client, email='fp@example.com')
    with make_client() as other_device:
        assert login(other_device, 'fp@example.com').status_code == 200
        with make_client() as anon:
            token = reset_flow(anon, 'fp@example.com', outbox)
            r = anon.post('/api/auth/password-reset/complete', json={'reset_token': token, 'new_password': NEW, 'confirm_password': NEW})
            assert r.status_code == 200
            # recovery token cannot be reused
            again = anon.post('/api/auth/password-reset/complete', json={'reset_token': token, 'new_password': 'Other!Pass9', 'confirm_password': 'Other!Pass9'})
            assert again.status_code == 400
        assert other_device.get('/api/auth/me').status_code == 401  # existing sessions invalidated
    assert client.get('/api/auth/me').status_code == 401
    assert login(make_client(), 'fp@example.com').status_code == 401  # old password no longer works
    assert login(make_client(), 'fp@example.com', NEW).status_code == 200
    db = db_session()
    assert db.query(models.User).filter_by(email='fp@example.com').count() == 1  # same account, not a new one
    db.close()


def test_password_reset_request_explains_why_no_code_is_sent(client, outbox):
    missing = client.post('/api/auth/password-reset/request', json={'email': 'unknown@example.com'})
    assert missing.status_code == 404 and missing.json()['detail']['code'] == 'ACCOUNT_NOT_FOUND'
    register(client, email='known@example.com')
    ok = client.post('/api/auth/password-reset/request', json={'email': 'known@example.com'})
    assert ok.status_code == 200 and 'known@example.com' in ok.json()['message']
    db = db_session()
    db.query(models.User).filter_by(email='known@example.com').update({'status': 'INACTIVE'})
    db.commit()
    with make_client() as c:
        suspended = c.post('/api/auth/password-reset/request', json={'email': 'known@example.com'})
    assert suspended.status_code == 403 and suspended.json()['detail']['code'] == 'ACCOUNT_SUSPENDED'
    db.query(models.User).filter_by(email='known@example.com').update({'status': 'DEACTIVATED'})
    db.commit()
    db.close()
    with make_client() as c:
        gone = c.post('/api/auth/password-reset/request', json={'email': 'known@example.com'})
    assert gone.status_code == 409 and gone.json()['detail']['code'] == 'ACCOUNT_DEACTIVATED'
    create_admin()
    admin = client.post('/api/auth/password-reset/request', json={'email': 'admin@example.com'})
    assert admin.status_code == 403 and admin.json()['detail']['code'] == 'ADMIN_ACCOUNT'
    assert [m['to'] for m in outbox.code_mails()] == ['known@example.com']  # only the active account got a code

def test_otp_is_hashed_and_wrong_code_attempt_limit(client, outbox):
    register(client, email='w@example.com')
    client.post('/api/auth/password-reset/request', json={'email': 'w@example.com'})
    code = outbox.last_code()
    db = db_session()
    row = db.query(models.EmailOTP).one()
    assert code not in row.otp_hash and len(row.otp_hash) == 64
    db.close()
    wrong = '000000' if code != '000000' else '111111'
    statuses = [client.post('/api/auth/password-reset/verify', json={'email': 'w@example.com', 'otp': wrong}).json()['detail']['code']
                for _ in range(5)]
    assert statuses[:4] == ['OTP_INVALID'] * 4 and statuses[4] == 'OTP_LOCKED'
    # after the limit even the correct code is refused
    r = client.post('/api/auth/password-reset/verify', json={'email': 'w@example.com', 'otp': code})
    assert r.status_code == 400


def test_expired_code_is_rejected(client, outbox):
    register(client, email='x@example.com')
    client.post('/api/auth/password-reset/request', json={'email': 'x@example.com'})
    db = db_session()
    db.query(models.EmailOTP).update({'expires_at': datetime.now(timezone.utc) - timedelta(seconds=1)})
    db.commit()
    db.close()
    r = client.post('/api/auth/password-reset/verify', json={'email': 'x@example.com', 'otp': outbox.last_code()})
    assert r.status_code == 400 and r.json()['detail']['code'] == 'OTP_INVALID'


def test_resend_cooldown_and_new_code_invalidates_old(client, outbox):
    register(client, email='rs@example.com')
    client.post('/api/auth/password-reset/request', json={'email': 'rs@example.com'})
    client.post('/api/auth/password-reset/request', json={'email': 'rs@example.com'})
    assert len(outbox.code_mails()) == 1  # second request inside the cooldown sends nothing
    first = outbox.last_code()
    db = db_session()
    db.query(models.EmailOTP).update({'created_at': datetime.now(timezone.utc) - timedelta(minutes=2)})
    db.commit()
    db.close()
    client.post('/api/auth/password-reset/request', json={'email': 'rs@example.com'})
    assert len(outbox.code_mails()) == 2
    second = outbox.last_code()
    if first != second:
        assert client.post('/api/auth/password-reset/verify', json={'email': 'rs@example.com', 'otp': first}).status_code == 400
    assert client.post('/api/auth/password-reset/verify', json={'email': 'rs@example.com', 'otp': second}).status_code == 200


def test_resend_cooldown_and_rate_limit(client, outbox):
    register(client, email='lim@example.com')
    first = client.post('/api/auth/password-reset/request', json={'email': 'lim@example.com'})
    again = client.post('/api/auth/password-reset/request', json={'email': 'lim@example.com'})
    assert first.status_code == 200 and again.status_code == 429 and again.json()['detail']['code'] == 'RATE_LIMITED'
    codes = [client.post('/api/auth/password-reset/request', json={'email': 'lim@example.com'}).status_code for _ in range(2)]
    assert codes == [429, 429] and len(outbox.code_mails()) == 1


def test_email_failure_is_reported_and_no_code_kept(client, outbox, monkeypatch):
    register(client, email='fail@example.com')

    def broken(*_args):
        raise EmailDeliveryError('down')

    monkeypatch.setattr(otp_service, 'send_email', broken)
    r = client.post('/api/auth/password-reset/request', json={'email': 'fail@example.com'})
    assert r.status_code == 503 and r.json()['detail']['code'] == 'EMAIL_FAILED'
    db = db_session()
    assert db.query(models.EmailOTP).count() == 0
    db.close()


def test_password_policy_and_confirmation_on_reset(client, outbox):
    register(client, email='pp@example.com')
    token = reset_flow(client, 'pp@example.com', outbox)
    weak = client.post('/api/auth/password-reset/complete', json={'reset_token': token, 'new_password': 'short', 'confirm_password': 'short'})
    mismatch = client.post('/api/auth/password-reset/complete', json={'reset_token': token, 'new_password': NEW, 'confirm_password': NEW + 'x'})
    assert weak.status_code == 422 and mismatch.status_code == 422
    assert 'do not match' in mismatch.json()['detail']['message']
    ok = client.post('/api/auth/password-reset/complete', json={'reset_token': token, 'new_password': NEW, 'confirm_password': NEW})
    assert ok.status_code == 200


def test_reset_code_cannot_restore_and_restore_code_cannot_reset(client, outbox):
    register(client, email='sep@example.com')
    client.post('/api/auth/password-reset/request', json={'email': 'sep@example.com'})
    reset_code = outbox.last_code()
    db = db_session()
    db.query(models.User).filter_by(email='sep@example.com').update({'status': 'DEACTIVATED'})
    db.commit()
    db.close()
    r = client.post('/api/auth/restore/verify', json={'email': 'sep@example.com', 'otp': reset_code})
    assert r.status_code == 400
    # and a deactivated account cannot use password reset to get back in
    assert client.post('/api/auth/password-reset/verify', json={'email': 'sep@example.com', 'otp': reset_code}).status_code == 400


# ----------------------------------------------------------------- account restoration

@needs_samples
def test_restore_deactivated_account_preserves_data(client, outbox):
    me = register(client, email='owner@example.com')
    assert add_building(client).status_code == 201
    before = client.get('/api/auth/me').json()['buildings']
    assert len(before[0]['bills']) == 13
    r = client.post('/api/auth/deactivate', json={'password': PASSWORD, 'reason': 'Other', 'rating': 4})
    assert r.status_code == 200 and client.get('/api/auth/me').status_code == 401

    with make_client() as c:
        assert login(c, 'owner@example.com').status_code == 401
        signup = c.post('/api/auth/register', json={'full_name': 'Owner', 'email': 'owner@example.com', 'password': NEW})
        assert signup.status_code == 409 and signup.json()['detail']['code'] == 'ACCOUNT_DEACTIVATED'
        assert c.post('/api/auth/restore/request', json={'email': 'owner@example.com'}).status_code == 200
        v = c.post('/api/auth/restore/verify', json={'email': 'owner@example.com', 'otp': outbox.last_code()})
        assert v.status_code == 200
        done = c.post('/api/auth/restore/complete', json={'restore_token': v.json()['restore_token'], 'new_password': NEW, 'confirm_password': NEW})
        assert done.status_code == 200
        body = done.json()
        assert body['user']['id'] == me['user']['id'] and body['user']['status'] == 'ACTIVE'
        assert body['buildings'] == before
        assert c.get('/api/auth/me').status_code == 200
    assert login(make_client(), 'owner@example.com', NEW).status_code == 200
    db = db_session()
    assert db.query(models.User).filter_by(email='owner@example.com').count() == 1
    assert db.query(models.Building).count() == 1 and db.query(models.Bill).count() == 13
    assert db.query(models.User).filter_by(email='owner@example.com').one().deleted_at is None
    db.close()


def test_restore_request_explains_why_no_code_is_sent(client, outbox):
    missing = client.post('/api/auth/restore/request', json={'email': 'never@example.com'})
    assert missing.status_code == 404 and missing.json()['detail']['code'] == 'ACCOUNT_NOT_FOUND'
    bad = client.post('/api/auth/restore/request', json={'email': 'not-an-email'})
    assert bad.status_code == 422 and 'valid email' in bad.json()['detail']['message']
    register(client, email='act@example.com')
    active = client.post('/api/auth/restore/request', json={'email': 'act@example.com'})
    assert active.status_code == 409 and active.json()['detail']['code'] == 'ACCOUNT_ACTIVE'
    db = db_session()
    db.query(models.User).filter_by(email='act@example.com').update({'status': 'INACTIVE'})
    db.commit()
    db.close()
    suspended = client.post('/api/auth/restore/request', json={'email': 'act@example.com'})
    assert suspended.status_code == 403 and suspended.json()['detail']['code'] == 'ACCOUNT_SUSPENDED'
    assert 'noreply@test' in suspended.json()['detail']['message']  # support contact shown
    assert outbox.code_mails() == []  # no code is ever sent in these cases


def test_restore_request_success_and_cooldown_messages(client, outbox):
    register(client, email='gone@example.com')
    client.post('/api/auth/deactivate', json={'password': PASSWORD})
    ok = client.post('/api/auth/restore/request', json={'email': 'gone@example.com'})
    assert ok.status_code == 200 and 'gone@example.com' in ok.json()['message']
    again = client.post('/api/auth/restore/request', json={'email': 'gone@example.com'})
    assert again.status_code == 429 and len(outbox.code_mails()) == 1


def test_restore_rejects_wrong_and_cross_account_codes(client, outbox):
    for email in ('a1@example.com', 'b1@example.com'):
        with make_client() as c:
            register(c, email=email)
            c.post('/api/auth/deactivate', json={'password': PASSWORD})
    client.post('/api/auth/restore/request', json={'email': 'a1@example.com'})
    code_a = outbox.last_code('a1@example.com')
    # B has no pending code, so A's code cannot restore B
    assert client.post('/api/auth/restore/verify', json={'email': 'b1@example.com', 'otp': code_a}).status_code == 400
    client.post('/api/auth/restore/request', json={'email': 'b1@example.com'})
    code_b = outbox.last_code('b1@example.com')
    if code_a != code_b:
        assert client.post('/api/auth/restore/verify', json={'email': 'b1@example.com', 'otp': code_a}).status_code == 400
    bad = client.post('/api/auth/restore/complete', json={'restore_token': 'x' * 40, 'new_password': NEW, 'confirm_password': NEW})
    assert bad.status_code == 400
    db = db_session()
    assert {u.status for u in db.query(models.User).all()} == {'DEACTIVATED'}
    db.close()


def test_admin_restoration_email_still_requires_owner_verification(client, outbox):
    register(client, email='d@example.com')
    client.post('/api/auth/deactivate', json={'password': PASSWORD})
    create_admin()
    with make_client() as admin:
        login(admin, 'admin@example.com')
        db = db_session()
        uid = db.query(models.User).filter_by(email='d@example.com').one().id
        db.close()
        blocked = admin.patch(f'/api/admin/users/{uid}/status', json={'status': 'ACTIVE'})
        assert blocked.status_code == 409 and blocked.json()['detail']['code'] == 'OWNER_DEACTIVATED'
        sent = admin.post(f'/api/admin/users/{uid}/send-restoration-email')
        assert sent.status_code == 200 and outbox[-1]['to'] == 'd@example.com'
        logs = admin.get('/api/admin/activity-logs').json()
        assert logs[0]['action_type'] == 'RESTORATION_EMAIL_SENT' and outbox.last_code() not in logs[0]['description']
    db = db_session()
    assert db.get(models.User, uid).status == 'DEACTIVATED'  # still deactivated until the owner verifies
    db.close()


# ----------------------------------------------------------------- informational emails

def test_welcome_and_deactivation_emails(client, outbox):
    register(client, email='hello@example.com', name='Ayesha Khan')
    welcome = outbox[-1]
    assert welcome['to'] == 'hello@example.com' and welcome['subject'] == 'Welcome to EnergiQ'
    assert 'Hello Ayesha' in welcome['text'] and 'support at noreply@test' in welcome['text']
    client.post('/api/auth/deactivate', json={'password': PASSWORD})
    assert outbox.subjects('hello@example.com')[-1] == 'Your EnergiQ account has been deactivated'
    assert '/restore-account' in outbox[-1]['text']


def test_password_changed_and_restored_emails(client, outbox):
    register(client, email='sec@example.com', name='Bilal Ahmed')
    r = client.post('/api/auth/change-password', json={'current_password': PASSWORD, 'new_password': NEW, 'confirm_password': NEW})
    assert r.status_code == 200
    changed = outbox[-1]
    assert changed['to'] == 'sec@example.com' and changed['subject'] == 'Your EnergiQ password was changed'
    assert 'changed from your account settings' in changed['text'] and '/forgot-password' in changed['text']

    with make_client() as anon:
        token = reset_flow(anon, 'sec@example.com', outbox)
        done = anon.post('/api/auth/password-reset/complete', json={'reset_token': token, 'new_password': 'Reset!Pass9', 'confirm_password': 'Reset!Pass9'})
        assert done.status_code == 200
    assert outbox[-1]['subject'] == 'Your EnergiQ password was changed' and 'reset using a code' in outbox[-1]['text']

    with make_client() as c:
        assert login(c, 'sec@example.com', 'Reset!Pass9').status_code == 200
        c.post('/api/auth/deactivate', json={'password': 'Reset!Pass9'})
        assert c.post('/api/auth/restore/request', json={'email': 'sec@example.com'}).status_code == 200
        v = c.post('/api/auth/restore/verify', json={'email': 'sec@example.com', 'otp': outbox.last_code('sec@example.com')})
        r = c.post('/api/auth/restore/complete', json={'restore_token': v.json()['restore_token'], 'new_password': NEW, 'confirm_password': NEW})
        assert r.status_code == 200
    restored = outbox[-1]
    assert restored['subject'] == 'Welcome back to EnergiQ' and 'Hello Bilal' in restored['text']


def test_failed_welcome_email_does_not_block_registration(client, outbox, monkeypatch):
    from app.services import notifications

    def broken(*_args):
        raise EmailDeliveryError('down')

    monkeypatch.setattr(notifications, 'send_email', broken)
    r = client.post('/api/auth/register', json={'full_name': 'No Mail', 'email': 'nomail@example.com', 'password': PASSWORD})
    assert r.status_code == 200 and client.get('/api/auth/me').status_code == 200


def test_replies_go_to_customer_support(monkeypatch):
    from app.services import email as email_service
    monkeypatch.setattr(email_service.settings, 'smtp_from_email', 'sender@example.com')
    monkeypatch.setattr(email_service.settings, 'support_email', 'help@example.com')
    msg = email_service.build_message('user@example.com', 'Hi', 'Body')
    assert msg['From'] == 'EnergiQ <sender@example.com>' and msg['Reply-To'] == 'help@example.com'
    monkeypatch.setattr(email_service.settings, 'support_email', '')  # support falls back to the sender
    assert email_service.build_message('user@example.com', 'Hi', 'Body')['Reply-To'] is None
