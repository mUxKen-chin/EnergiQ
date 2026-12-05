"""Interactive (user-assisted) PITC bill retrieval.

Since late November 2026 the PITC bill portal asks for a picture CAPTCHA before it shows a bill.
EnergiQ never tries to read that code itself. Instead:

1. ``start`` opens the portal in Chromium, chooses "Customer ID", fills in the building's
   Customer ID and returns a screenshot of the portal's CAPTCHA image.
2. The signed-in user reads the picture in EnergiQ and types the code.
3. ``submit`` enters the user's code into that same portal session and presses Search. A wrong
   code returns the portal's new picture; a correct code returns the bill as PDF bytes.

If the portal shows no CAPTCHA (for example if PITC removes it again), ``start`` searches straight
away and returns the PDF, so the same API also covers fully automatic retrieval.

Threading: Playwright's synchronous objects may only be used on the thread that created them,
while FastAPI runs each request on a pool thread. All browser work therefore runs on one
dedicated worker thread; request threads send it commands through a queue and wait for the
result. Each session is an isolated browser context (its own cookies) and is always closed after
success, failure, cancellation or 3 minutes of inactivity.
"""
from __future__ import annotations

import logging
import queue
import re
import secrets
import threading
import time
from concurrent.futures import Future
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass, field
from typing import Any, Callable

from ..config import settings
from ..constants import PROVIDERS
from .bills import CAPTCHA_MESSAGE, ProviderError

log = logging.getLogger('energiq.portal')

CODE_PATTERN = re.compile(r'^[A-Za-z0-9]{1,12}$')
PORTAL_LOAD_ATTEMPTS = 3
PORTAL_LOAD_TIMEOUT_MS = 30000
PORTAL_RETRY_PAUSE_SECONDS = 2
UNAVAILABLE_MESSAGE = ('The {provider} bill portal (bill.pitc.com.pk) is not responding right now. This is a problem on '
                       'the PITC website, not in EnergiQ. Please try again in a few minutes, or upload the bill PDF instead.')
WRONG_CODE_TEXT = 'invalid captcha'
NOT_FOUND_TERMS = ('not found', 'no record', 'no bill', 'does not exist', 'is invalid')


@dataclass
class CaptchaChallenge:
    session_id: str
    image_png: bytes
    attempts_left: int
    expires_in: int
    message: str = ''


@dataclass
class PortalResult:
    pdf: bytes


@dataclass
class _Session:
    id: str
    user_id: int
    building_id: int
    bill_id: int | None
    purpose: str  # 'retrieve' | 'download'
    provider: str
    customer_id: str
    expires_at: float
    attempts: int = 0
    # Browser objects: only ever touched on the worker thread.
    context: Any = None
    page: Any = None
    popups: list = field(default_factory=list)


class PortalSessionManager:
    def __init__(self):
        self._commands: queue.Queue = queue.Queue()
        self._sessions: dict[str, _Session] = {}
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._playwright = None
        self._browser = None
        self._idle_since = time.monotonic()

    # ------------------------------------------------------------------ configuration

    @property
    def ttl_seconds(self) -> int:
        return settings.portal_session_minutes * 60

    @property
    def max_attempts(self) -> int:
        return settings.portal_captcha_attempts

    def _timeout_ms(self) -> int:
        return settings.lesco_api_timeout * 1000

    # ------------------------------------------------------------------ public API (request threads)

    def start(self, *, user_id: int, building_id: int, provider: str, customer_id: str,
              purpose: str = 'retrieve', bill_id: int | None = None) -> CaptchaChallenge | PortalResult:
        provider = provider.upper()
        if provider not in PROVIDERS:
            raise ProviderError('Only LESCO and FESCO are supported.', 'UNSUPPORTED_PROVIDER')
        with self._lock:
            # One live portal session per user: starting again replaces the previous one.
            previous = [s.id for s in self._sessions.values() if s.user_id == user_id]
            active_others = sum(1 for s in self._sessions.values() if s.user_id != user_id)
        for sid in previous:
            self._close(sid)
        if active_others >= settings.max_portal_sessions:
            raise ProviderError('The bill portal service is busy. Please try again in a minute.', 'BUSY', retryable=True)
        session = _Session(id=secrets.token_urlsafe(24), user_id=user_id, building_id=building_id, bill_id=bill_id,
                           purpose=purpose, provider=provider, customer_id=customer_id,
                           expires_at=time.monotonic() + self.ttl_seconds)
        with self._lock:
            self._sessions[session.id] = session
        try:
            return self._call(lambda: self._open(session))
        except BaseException:
            self._close(session.id)
            raise

    def submit(self, session_id: str, user_id: int, code: str) -> CaptchaChallenge | PortalResult:
        session = self._owned(session_id, user_id)
        code = (code or '').strip()
        if not CODE_PATTERN.match(code):
            raise ProviderError('Enter the letters and numbers shown in the picture.', 'INVALID_CODE_FORMAT')
        try:
            return self._call(lambda: self._submit(session, code))
        except ProviderError as exc:
            if exc.code != 'INVALID_CODE_FORMAT':
                self._close(session_id)
            raise
        except BaseException:
            self._close(session_id)
            raise

    def refresh(self, session_id: str, user_id: int) -> CaptchaChallenge:
        session = self._owned(session_id, user_id)
        try:
            return self._call(lambda: self._refresh(session))
        except BaseException:
            self._close(session_id)
            raise

    def cancel(self, session_id: str, user_id: int) -> None:
        with self._lock:
            session = self._sessions.get(session_id)
        if session and session.user_id == user_id:
            self._close(session_id)

    def describe(self, session_id: str, user_id: int) -> dict:
        """Metadata the API needs (building, bill, purpose). Never exposes browser objects."""
        s = self._owned(session_id, user_id)
        return {'building_id': s.building_id, 'bill_id': s.bill_id, 'purpose': s.purpose,
                'provider': s.provider, 'customer_id': s.customer_id}

    def active_count(self) -> int:
        with self._lock:
            return len(self._sessions)

    def shutdown(self) -> None:
        with self._lock:
            ids = list(self._sessions)
        for sid in ids:
            self._close(sid)
        if self._thread and self._thread.is_alive():
            self._commands.put(None)
            self._thread.join(timeout=15)

    # ------------------------------------------------------------------ worker plumbing

    def _owned(self, session_id: str, user_id: int) -> _Session:
        with self._lock:
            session = self._sessions.get(session_id)
        if not session or session.user_id != user_id:
            raise ProviderError('This portal session has ended. Please start again.', 'SESSION_EXPIRED')
        if time.monotonic() > session.expires_at:
            self._close(session_id)
            raise ProviderError('The picture code expired. Please start again.', 'SESSION_EXPIRED')
        return session

    def _call(self, fn: Callable[[], Any], timeout: float | None = None) -> Any:
        self._ensure_worker()
        future: Future = Future()
        self._commands.put((fn, future))
        try:
            return future.result(timeout=timeout or (self._timeout_ms() / 1000) * 2 + 30)
        except FutureTimeout:
            raise ProviderError('The bill portal took too long to respond. Please try again later.', 'PORTAL_TIMEOUT', retryable=True)

    def _ensure_worker(self):
        with self._lock:
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._run, name='energiq-portal', daemon=True)
                self._thread.start()

    def _run(self):
        while True:
            try:
                item = self._commands.get(timeout=5)
            except queue.Empty:
                self._sweep()
                continue
            if item is None:
                break
            fn, future = item
            if future.set_running_or_notify_cancel():
                try:
                    future.set_result(fn())
                except BaseException as exc:  # handed back to the waiting request thread
                    future.set_exception(exc)
            self._sweep()
        self._stop_browser()

    def _sweep(self):
        now = time.monotonic()
        with self._lock:
            expired = [s for s in self._sessions.values() if now > s.expires_at]
            for s in expired:
                del self._sessions[s.id]
            empty = not self._sessions
        for s in expired:
            self._dispose(s)
        if empty and self._browser is not None and now - self._idle_since > 120:
            self._stop_browser()
        if not empty:
            self._idle_since = now

    def _close(self, session_id: str):
        with self._lock:
            session = self._sessions.pop(session_id, None)
        if session is None:
            return
        if threading.current_thread() is self._thread:
            self._dispose(session)
        elif self._thread and self._thread.is_alive():
            self._commands.put((lambda: self._dispose(session), Future()))

    def _dispose(self, session: _Session):
        try:
            if session.context is not None:
                session.context.close()
        except Exception:  # the context may already be gone
            pass
        session.context = session.page = None
        session.popups.clear()

    def _browser_instance(self):
        if self._browser is None or not self._browser.is_connected():
            from playwright.sync_api import sync_playwright
            if self._playwright is None:
                self._playwright = sync_playwright().start()
            self._browser = self._playwright.chromium.launch(headless=True)
        self._idle_since = time.monotonic()
        return self._browser

    def _stop_browser(self):
        for closer in (lambda: self._browser and self._browser.close(), lambda: self._playwright and self._playwright.stop()):
            try:
                closer()
            except Exception:
                pass
        self._browser = None
        self._playwright = None

    # ------------------------------------------------------------------ browser work (worker thread only)

    def _translate(self, provider: str, exc: Exception) -> ProviderError:
        from playwright.sync_api import Error as PlaywrightError
        from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
        if isinstance(exc, ProviderError):
            return exc
        if isinstance(exc, PlaywrightTimeoutError):
            return ProviderError(f'The {provider} bill portal took too long to respond. Please try again later.', 'PORTAL_TIMEOUT', retryable=True)
        if isinstance(exc, PlaywrightError) and "Executable doesn't exist" in str(exc):
            return ProviderError('Automatic retrieval is not available on this server (browser not installed). Upload the bill PDF instead.', 'BROWSER_MISSING')
        log.warning('Portal session error (%s): %s', type(exc).__name__, str(exc)[:200])
        return ProviderError(UNAVAILABLE_MESSAGE.format(provider=provider), 'PORTAL_UNAVAILABLE', retryable=True)

    def _open(self, s: _Session):
        try:
            s.context = self._browser_instance().new_context()
            s.page = s.context.new_page()
            s.page.set_default_timeout(self._timeout_ms())
            s.page.on('popup', lambda popup: s.popups.append(popup))
            url = PROVIDERS[s.provider]['url']
            self._goto_portal(s, url)
            try:
                self._choose_customer_id(s)
                s.page.locator('#searchTextBox, input[type="text"]').first.fill(s.customer_id, timeout=10000)
            except Exception:
                raise ProviderError(f'The {s.provider} bill portal did not show the expected search form. It may be '
                                    'temporarily unavailable or its layout may have changed. You can upload the PDF instead.',
                                    'PORTAL_CHANGED')
            if s.page.locator('#captchaImage').count() == 0:
                # No CAPTCHA on the portal: search straight away (fully automatic retrieval).
                s.page.get_by_role('button', name=re.compile('search', re.I)).click(timeout=10000)
                pdf = self._bill_pdf_or_error(s, allow_retry=False)
                self._close(s.id)
                return pdf
            return self._challenge(s)
        except Exception as exc:
            raise self._translate(s.provider, exc)

    def _goto_portal(self, s: _Session, url: str):
        """Open the portal, retrying because PITC is often slow or briefly returns errors (e.g. 503)."""
        from playwright.sync_api import Error as PlaywrightError
        last: Exception | None = None
        for attempt in range(PORTAL_LOAD_ATTEMPTS):
            if attempt:
                time.sleep(PORTAL_RETRY_PAUSE_SECONDS * attempt)
            try:
                response = s.page.goto(url, wait_until='domcontentloaded', timeout=PORTAL_LOAD_TIMEOUT_MS)
                if response is not None and response.status >= 500:
                    last = ProviderError(UNAVAILABLE_MESSAGE.format(provider=s.provider), 'PORTAL_UNAVAILABLE', retryable=True)
                    log.info('%s portal returned HTTP %s (attempt %s)', s.provider, response.status, attempt + 1)
                    continue
                if s.page.locator('#searchTextBox, input[type="text"]').count() == 0:
                    last = ProviderError(UNAVAILABLE_MESSAGE.format(provider=s.provider), 'PORTAL_UNAVAILABLE', retryable=True)
                    continue
                return
            except PlaywrightError as exc:  # timeouts and network errors
                if "Executable doesn't exist" in str(exc):
                    raise
                last = exc
                log.info('%s portal did not load (attempt %s): %s', s.provider, attempt + 1, str(exc)[:120])
        raise last if last else ProviderError(UNAVAILABLE_MESSAGE.format(provider=s.provider), 'PORTAL_UNAVAILABLE')

    def _customer_id_selected(self, s: _Session) -> bool:
        radio = s.page.get_by_label('Customer ID', exact=True)
        return radio.count() == 0 or radio.first.is_checked()

    def _choose_customer_id(self, s: _Session):
        """Select "Customer ID" and wait for any reload that selection causes."""
        from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
        if self._customer_id_selected(s):
            return
        radio = s.page.get_by_label('Customer ID', exact=True)
        if radio.count():
            radio.first.check(timeout=15000)
        else:
            s.page.get_by_text('Customer ID', exact=True).click(timeout=15000)
        try:
            s.page.wait_for_load_state('networkidle', timeout=15000)
        except PlaywrightTimeoutError:
            pass

    def _challenge(self, s: _Session, message: str = '') -> CaptchaChallenge:
        image = s.page.locator('#captchaImage')
        s.page.wait_for_function(
            "() => { const i = document.querySelector('#captchaImage'); return i && i.complete && i.naturalWidth > 0 }",
            timeout=15000)
        png = image.screenshot(timeout=10000)
        s.expires_at = time.monotonic() + self.ttl_seconds
        return CaptchaChallenge(session_id=s.id, image_png=png, attempts_left=self.max_attempts - s.attempts,
                                expires_in=self.ttl_seconds, message=message)

    def _submit(self, s: _Session, code: str):
        if s.page is None:
            raise ProviderError('This portal session has ended. Please start again.', 'SESSION_EXPIRED')
        try:
            # Re-selecting an option can reload the page and replace the picture, so only fix it if needed.
            if not self._customer_id_selected(s):
                raise ProviderError('The portal page changed while you were typing. Please start again.', 'SESSION_EXPIRED')
            box = s.page.locator('#searchTextBox')
            if box.count() and box.input_value() != s.customer_id:
                box.fill(s.customer_id)
            s.page.fill('#captchaInput', code, timeout=10000)
            s.page.click('#btnSearch', timeout=10000)
            result = self._bill_pdf_or_error(s, allow_retry=True)
            if isinstance(result, PortalResult):
                self._close(s.id)
            return result
        except Exception as exc:
            raise self._translate(s.provider, exc)

    def _bill_pdf_or_error(self, s: _Session, allow_retry: bool):
        from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
        page = s.page
        try:
            page.wait_for_load_state('networkidle', timeout=20000)
        except PlaywrightTimeoutError:
            pass
        bill_page = s.popups[-1] if s.popups else page
        try:
            bill_page.wait_for_load_state('domcontentloaded', timeout=20000)
        except PlaywrightTimeoutError:
            pass
        bill_page.wait_for_timeout(1000)
        still_on_form = bill_page is page and page.locator('#captchaInput').count() > 0
        if still_on_form:
            body = (page.locator('body').inner_text(timeout=5000) or '').lower()
            if WRONG_CODE_TEXT in body:
                s.attempts += 1
                if not allow_retry:
                    raise ProviderError(CAPTCHA_MESSAGE.format(provider=s.provider), 'CAPTCHA_REQUIRED')
                if s.attempts >= self.max_attempts:
                    raise ProviderError('Too many incorrect picture codes. Please start again.', 'TOO_MANY_ATTEMPTS')
                return self._challenge(s, 'That code was not correct. A new picture has been loaded; please try again.')
            if any(term in body for term in NOT_FOUND_TERMS):
                raise ProviderError(f'The {s.provider} portal did not find a bill for this Customer ID. '
                                    'Check the Customer ID printed on your bill.', 'NOT_FOUND')
            raise ProviderError(f'The {s.provider} portal did not open the bill. Please try again, or upload the PDF instead.',
                                'PORTAL_CHANGED')
        return PortalResult(pdf=bill_page.pdf(format='A4', print_background=True))

    def _refresh(self, s: _Session) -> CaptchaChallenge:
        if s.page is None:
            raise ProviderError('This portal session has ended. Please start again.', 'SESSION_EXPIRED')
        try:
            before = s.page.get_attribute('#captchaImage', 'src')
            s.page.click('#refreshCaptcha', timeout=10000)
            s.page.wait_for_function(
                "(old) => { const i = document.querySelector('#captchaImage'); return i && i.getAttribute('src') !== old }",
                arg=before, timeout=10000)
            return self._challenge(s, 'A new picture has been loaded.')
        except Exception as exc:
            raise self._translate(s.provider, exc)


portal_sessions = PortalSessionManager()
