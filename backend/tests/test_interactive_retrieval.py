"""Interactive (user-assisted CAPTCHA) retrieval: API behaviour and the real browser session manager.

The real PITC portal cannot be used here because a person must read its picture code. Instead:
* the API tests replace the session manager with a scripted fake, and
* the manager tests drive real Chromium against a small local imitation of the PITC search form.
"""
import struct
import threading
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs

import pytest

from app import models
from app.constants import PROVIDERS
from app.services.bills import ProviderError
from app.services.portal_sessions import CaptchaChallenge, PortalResult, PortalSessionManager
from conftest import FESCO_ID, FESCO_PDF, add_building, db_session, make_client, needs_samples, register

PNG = b'\x89PNG\r\n\x1a\n'


def tiny_png(seed: int = 0) -> bytes:
    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data) & 0xffffffff)
    raw = b''.join(b'\x00' + bytes([seed % 256, 0, 0]) * 4 for _ in range(2))
    return PNG + chunk(b'IHDR', struct.pack('>IIBBBBB', 4, 2, 8, 2, 0, 0, 0)) + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b'')


# ----------------------------------------------------------------- API with a scripted manager

class FakeManager:
    """Answer 'GOOD' is correct; anything else returns a new picture. No browser involved."""

    def __init__(self, pdf: bytes | None, captcha: bool = True, error: ProviderError | None = None):
        self.pdf, self.captcha, self.error = pdf, captcha, error
        self.sessions: dict[str, dict] = {}
        self.cancelled: list[str] = []

    def _challenge(self, sid, message=''):
        s = self.sessions[sid]
        return CaptchaChallenge(session_id=sid, image_png=tiny_png(s['attempts']), attempts_left=5 - s['attempts'],
                                expires_in=180, message=message)

    def start(self, *, user_id, building_id, provider, customer_id, purpose='retrieve', bill_id=None):
        if self.error:
            raise self.error
        if not self.captcha:
            return PortalResult(self.pdf)
        sid = f'sid-{len(self.sessions) + 1}'
        self.sessions[sid] = {'user_id': user_id, 'building_id': building_id, 'bill_id': bill_id, 'purpose': purpose,
                              'provider': provider, 'customer_id': customer_id, 'attempts': 0}
        return self._challenge(sid)

    def describe(self, sid, user_id):
        s = self.sessions.get(sid)
        if not s or s['user_id'] != user_id:
            raise ProviderError('This portal session has ended. Please start again.', 'SESSION_EXPIRED')
        return {k: s[k] for k in ('building_id', 'bill_id', 'purpose', 'provider', 'customer_id')}

    def submit(self, sid, user_id, code):
        self.describe(sid, user_id)
        if code != 'GOOD':
            self.sessions[sid]['attempts'] += 1
            return self._challenge(sid, 'That code was not correct.')
        del self.sessions[sid]
        return PortalResult(self.pdf)

    def refresh(self, sid, user_id):
        self.describe(sid, user_id)
        return self._challenge(sid, 'A new picture has been loaded.')

    def cancel(self, sid, user_id):  # mirrors the real manager: only the owner can cancel
        s = self.sessions.get(sid)
        if s and s['user_id'] == user_id:
            self.cancelled.append(sid)
            del self.sessions[sid]


@pytest.fixture
def fake_manager(monkeypatch):
    from app.routers import retrieval
    fake = FakeManager(FESCO_PDF.read_bytes() if FESCO_PDF.exists() else None)
    monkeypatch.setattr(retrieval, 'portal_sessions', fake)
    return fake


@needs_samples
def test_interactive_retrieval_wrong_then_right_code(client, fake_manager):
    register(client)
    bid = add_building(client, 'FESCO', retrieve=False).json()['id']
    start = client.post(f'/api/buildings/{bid}/retrieval-session')
    assert start.status_code == 200
    body = start.json()
    assert body['status'] == 'captcha' and body['captcha_image'].startswith('data:image/png;base64,') and body['attempts_left'] == 5
    wrong = client.post(f"/api/retrieval-sessions/{body['session_id']}/submit", json={'code': 'nope'})
    assert wrong.json()['status'] == 'captcha' and wrong.json()['attempts_left'] == 4
    refreshed = client.post(f"/api/retrieval-sessions/{body['session_id']}/refresh")
    assert refreshed.json()['status'] == 'captcha'
    done = client.post(f"/api/retrieval-sessions/{body['session_id']}/submit", json={'code': 'GOOD'})
    assert done.status_code == 200 and done.json()['status'] == 'completed'
    building = done.json()['building']
    assert len(building['bills']) == 13 and building['retrieval']['status'] == 'SUCCESS'
    assert building['bills'][0]['retrieval_method'] == 'AUTOMATIC'


@needs_samples
def test_portal_without_captcha_completes_immediately(client, fake_manager):
    fake_manager.captcha = False
    register(client)
    bid = add_building(client, 'FESCO', retrieve=False).json()['id']
    r = client.post(f'/api/buildings/{bid}/retrieval-session')
    assert r.json()['status'] == 'completed' and len(r.json()['building']['bills']) == 13


@needs_samples
def test_interactive_download_returns_verified_pdf(client, fake_manager):
    register(client)
    fake_manager.captcha = False  # store the bills first (portal answers without a picture)
    bid = add_building(client, 'FESCO').json()['id']
    fake_manager.captcha = True
    bills = client.get(f'/api/buildings/{bid}').json()['bills']
    history = client.post(f"/api/bills/{bills[4]['id']}/download-session")
    assert history.status_code == 409 and history.json()['detail']['code'] == 'ORIGINAL_UNAVAILABLE'
    start = client.post(f"/api/bills/{bills[0]['id']}/download-session").json()
    r = client.post(f"/api/retrieval-sessions/{start['session_id']}/submit", json={'code': 'GOOD'})
    assert r.status_code == 200 and r.headers['content-type'] == 'application/pdf'
    assert r.content == FESCO_PDF.read_bytes() and f'ending-{FESCO_ID[-4:]}' in r.headers['content-disposition']


@needs_samples
def test_sessions_belong_to_their_user(client, fake_manager):
    register(client, email='a@example.com')
    bid = add_building(client, 'FESCO', retrieve=False).json()['id']
    sid = client.post(f'/api/buildings/{bid}/retrieval-session').json()['session_id']
    with make_client() as other:
        register(other, email='b@example.com')
        assert other.post(f'/api/buildings/{bid}/retrieval-session').status_code == 404
        assert other.post(f'/api/retrieval-sessions/{sid}/submit', json={'code': 'GOOD'}).status_code == 410
        assert other.post(f'/api/retrieval-sessions/{sid}/refresh').status_code == 410
        other.delete(f'/api/retrieval-sessions/{sid}')
    assert sid in fake_manager.sessions  # the other user's cancel had no effect
    db = db_session()
    assert db.query(models.Bill).count() == 0
    db.close()


def test_portal_errors_are_reported_on_the_building(client, fake_manager):
    register(client)
    bid = add_building(client, 'FESCO', customer_id='9876543210', retrieve=False).json()['id']
    fake_manager.error = ProviderError('The FESCO portal did not find a bill for this Customer ID.', 'NOT_FOUND')
    r = client.post(f'/api/buildings/{bid}/retrieval-session')
    assert r.status_code == 404 and r.json()['detail']['code'] == 'NOT_FOUND'
    status = client.get(f'/api/buildings/{bid}').json()['retrieval']
    assert status['status'] == 'FAILED' and 'did not find' in status['message']


def test_wrong_pdf_from_portal_is_not_stored(client, fake_manager):
    fake_manager.pdf = b'%PDF-1.4 not a bill'
    fake_manager.captcha = False
    register(client)
    bid = add_building(client, 'FESCO', customer_id='9876543210', retrieve=False).json()['id']
    r = client.post(f'/api/buildings/{bid}/retrieval-session')
    assert r.status_code == 422
    assert client.get(f'/api/buildings/{bid}').json()['bills'] == []


def test_code_format_is_validated(client, fake_manager):
    register(client)
    assert client.post('/api/retrieval-sessions/x/submit', json={'code': ''}).status_code == 422
    assert client.post('/api/retrieval-sessions/x/submit', json={'code': 'a' * 13}).status_code == 422


def test_creating_a_building_does_not_start_retrieval(client, portal):
    register(client)
    b = add_building(client, 'FESCO', customer_id='9876543210', retrieve=False).json()
    assert b['retrieval']['status'] == 'IDLE' and portal.calls == 0


# ----------------------------------------------------------------- real Chromium against a local imitation of PITC

ANSWER = 'K7Q2P'
FORM = """<!doctype html><html><body><form method="post" action="/fescobill">
<input type="radio" id="rb0" name="rbSearchByList" value="ref" {ref}><label for="rb0">Reference No</label>
<input type="radio" id="rb1" name="rbSearchByList" value="cid" {cid}><label for="rb1">Customer ID</label>
<input type="text" id="searchTextBox" name="searchTextBox" value="{value}">
<div class="color-red">{error}</div>
{captcha}
<input type="submit" id="btnSearch" name="btnSearch" value="Search">
</form></body></html>"""
CAPTCHA_BLOCK = """<img id="captchaImage" alt="CAPTCHA Image" src="/captcha.png?n={n}">
<button type="button" id="refreshCaptcha" onclick="document.getElementById('captchaImage').src='/captcha.png?n='+Date.now()">refresh</button>
<label for="captchaInput">Enter the code from the image</label><input type="text" id="captchaInput" name="captchaInput">"""


class FakePitc(BaseHTTPRequestHandler):
    captcha = True
    counter = 0
    fail_next = 0  # answer the next N form requests with 503, like the real portal sometimes does

    def log_message(self, *_):
        pass

    def _send(self, status, body, ctype='text/html'):
        data = body if isinstance(body, bytes) else body.encode()
        self.send_response(status)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _form(self, value='', error='', cid=False):
        FakePitc.counter += 1
        captcha = CAPTCHA_BLOCK.format(n=FakePitc.counter) if FakePitc.captcha else ''
        return FORM.format(ref='' if cid else 'checked', cid='checked' if cid else '', value=value, error=error, captcha=captcha)

    def do_GET(self):
        if self.path.startswith('/captcha.png'):
            return self._send(200, tiny_png(FakePitc.counter), 'image/png')
        if self.path.startswith('/bill'):
            return self._send(200, '<html><body><h1>ELECTRICITY CONSUMER BILL</h1><p>Fake bill page</p></body></html>')
        if FakePitc.fail_next > 0:
            FakePitc.fail_next -= 1
            return self._send(503, '<html><body>Service Unavailable</body></html>')
        return self._send(200, self._form())

    def do_POST(self):
        fields = parse_qs(self.rfile.read(int(self.headers.get('Content-Length', 0))).decode())
        value = fields.get('searchTextBox', [''])[0]
        cid = fields.get('rbSearchByList', [''])[0] == 'cid'
        if FakePitc.captcha and fields.get('captchaInput', [''])[0] != ANSWER:
            return self._send(200, self._form(value, 'Invalid CAPTCHA code. Please try again.', cid))
        if value == '0000000000':
            return self._send(200, self._form(value, 'Record not found.', cid))
        self.send_response(302)
        self.send_header('Location', '/bill')
        self.end_headers()


def _chromium_available() -> bool:
    try:
        from playwright.sync_api import sync_playwright
        import os
        with sync_playwright() as p:
            return os.path.exists(p.chromium.executable_path)
    except Exception:
        return False


needs_chromium = pytest.mark.skipif(not _chromium_available(), reason='Chromium for Playwright is not installed')


@pytest.fixture
def local_portal(monkeypatch):
    server = ThreadingHTTPServer(('127.0.0.1', 0), FakePitc)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    FakePitc.captcha = True
    FakePitc.fail_next = 0
    from app.services import portal_sessions as module
    monkeypatch.setattr(module, 'PORTAL_RETRY_PAUSE_SECONDS', 0)
    monkeypatch.setitem(PROVIDERS['FESCO'], 'url', f'http://127.0.0.1:{server.server_port}/fescobill')
    manager = PortalSessionManager()
    yield manager
    manager.shutdown()
    server.shutdown()


@needs_chromium
def test_manager_full_flow_against_local_portal(local_portal):
    m = local_portal
    ch = m.start(user_id=1, building_id=1, provider='FESCO', customer_id='1234567890')
    assert isinstance(ch, CaptchaChallenge) and ch.image_png.startswith(PNG) and ch.attempts_left == 5
    wrong = m.submit(ch.session_id, 1, 'WRONG1')
    assert isinstance(wrong, CaptchaChallenge) and wrong.attempts_left == 4 and 'not correct' in wrong.message
    refreshed = m.refresh(ch.session_id, 1)
    assert isinstance(refreshed, CaptchaChallenge)
    with pytest.raises(ProviderError) as other:
        m.submit(ch.session_id, 2, ANSWER)
    assert other.value.code == 'SESSION_EXPIRED'
    done = m.submit(ch.session_id, 1, ANSWER)
    assert isinstance(done, PortalResult) and done.pdf.startswith(b'%PDF-')
    assert m.active_count() == 0  # closed after success
    with pytest.raises(ProviderError):
        m.submit(ch.session_id, 1, ANSWER)


@needs_chromium
def test_manager_not_found_attempt_limit_and_no_captcha(local_portal, monkeypatch):
    m = local_portal
    ch = m.start(user_id=1, building_id=1, provider='FESCO', customer_id='0000000000')
    with pytest.raises(ProviderError) as nf:
        m.submit(ch.session_id, 1, ANSWER)
    assert nf.value.code == 'NOT_FOUND' and m.active_count() == 0

    from app.services import portal_sessions as module
    monkeypatch.setattr(module.settings, 'portal_captcha_attempts', 2)
    ch = m.start(user_id=1, building_id=1, provider='FESCO', customer_id='1234567890')
    assert isinstance(m.submit(ch.session_id, 1, 'BAD1'), CaptchaChallenge)
    with pytest.raises(ProviderError) as many:
        m.submit(ch.session_id, 1, 'BAD2')
    assert many.value.code == 'TOO_MANY_ATTEMPTS' and m.active_count() == 0

    FakePitc.captcha = False
    result = m.start(user_id=1, building_id=1, provider='FESCO', customer_id='1234567890')
    assert isinstance(result, PortalResult) and result.pdf.startswith(b'%PDF-') and m.active_count() == 0


@needs_chromium
def test_manager_session_expiry_and_one_session_per_user(local_portal, monkeypatch):
    m = local_portal
    first = m.start(user_id=7, building_id=1, provider='FESCO', customer_id='1234567890')
    second = m.start(user_id=7, building_id=1, provider='FESCO', customer_id='1234567890')
    assert m.active_count() == 1  # starting again replaced the first session
    with pytest.raises(ProviderError):
        m.submit(first.session_id, 7, ANSWER)
    from app.services import portal_sessions as module
    monkeypatch.setattr(module.settings, 'portal_session_minutes', 0)
    m._sessions[second.session_id].expires_at = 0
    with pytest.raises(ProviderError) as expired:
        m.submit(second.session_id, 7, ANSWER)
    assert expired.value.code == 'SESSION_EXPIRED' and m.active_count() == 0


@needs_samples
def test_upload_updates_the_building_status_line(client):
    register(client)
    bid = add_building(client, 'FESCO', retrieve=False).json()['id']
    r = client.post(f'/api/buildings/{bid}/upload-bill', files={'file': ('b.pdf', FESCO_PDF.read_bytes(), 'application/pdf')})
    status = r.json()['building']['retrieval']
    assert status['status'] == 'SUCCESS' and 'uploaded PDF' in status['message']


@needs_chromium
def test_manager_retries_when_the_portal_is_briefly_unavailable(local_portal):
    m = local_portal
    FakePitc.fail_next = 2  # two 503 answers, then the form
    ch = m.start(user_id=1, building_id=1, provider='FESCO', customer_id='1234567890')
    assert isinstance(ch, CaptchaChallenge)
    m.cancel(ch.session_id, 1)
    FakePitc.fail_next = 10  # never recovers
    with pytest.raises(ProviderError) as down:
        m.start(user_id=1, building_id=1, provider='FESCO', customer_id='1234567890')
    assert down.value.code == 'PORTAL_UNAVAILABLE' and 'not in EnergiQ' in down.value.message
    assert m.active_count() == 0
