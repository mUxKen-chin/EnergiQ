# EnergiQ — Implementation report (13 Nov 2026)

## 1. Starting point

The baseline was commit `de5912d`. These issues were found during inspection:

- **Meter ownership:** buildings were unique only per user. one FESCO meter was registered to two accounts.
- **Customer ID length:** LESCO Customer IDs were assumed to be 11 digits. Real LESCO bills use 7, so every LESCO building and upload was rejected.
- **LESCO extraction:**
  - "Grand Total" was missed because Urdu text sits between the label and the value.
  - 5 of the 12 history rows were lost because of status codes such as `EX`.
- **Login and account status:**
  - Login revealed suspended and deactivated accounts with their own error messages, and the login page offered restoration.
  - The admin status endpoint could reactivate owner-deactivated accounts.
  - `PATCH /buildings/{id}/status` accepted values that did not fit the column.
- **Unfinished features:**
  - Forgot password was not implemented; the UI showed a "not configured" error.
  - Bill download did not exist.
- **Data handling:**
  - `billing_month` was a string, so ordering depended on parsing.
  - `persist_bill` committed several times instead of once.
  - Bill retrieval ran inside the HTTP request, so the request could take more than a minute.
  - Building edits had no `IntegrityError` handling.
- **Sessions and secrets:**
  - Refresh rotation had no reuse detection, and two tabs refreshing at once could sign the user out.
  - The database password was hardcoded in `alembic.ini`, and `config.py` had insecure defaults.
  - There was no rate limiting.
- **Frontend:**
  - Fabricated content: a "Demo Data" badge on every page, fake notifications, simulated monitoring, fake fallback names, "AI-powered" metadata and an "illustrative" anomaly chart.
  - Controls that did nothing: toolbar filters, Export CSV, Save scenario, Remember me, settings toggles.
  - The bills sort was wrong (string `localeCompare`), and chart labels dropped the year.
  - The frontend API port (8001) did not match the documented and Docker setup (8000).

## 2. Database (migration `0003_integrity_and_recovery`)

| Table | Change |
|---|---|
| `buildings` | `consumer_id` renamed to `customer_id`. **Unique `(provider, customer_id)` across all accounts.** `status` widened to 20. New `retrieval_status`, `retrieval_message` and `retrieval_updated_at` columns |
| `bills` | `billing_month` is now a `DATE` (converted with `to_date(...,'Mon YYYY')`). New `record_type` (`BILL`/`HISTORY`), `due_date` and `amount_after_due` columns. `API` renamed to `AUTOMATIC` |
| `account_recovery_otps` | Renamed to `email_otps`. New `purpose` (`PASSWORD_RESET`/`ACCOUNT_RESTORE`), `verified_at`, `action_token_hash` and `action_token_expires_at` columns |
| `auth_sessions` | New `previous_refresh_token_hash` and `rotated_at` columns (rotation grace window and reuse detection) |

- The migration stops with an error if duplicate meters exist; it never deletes them.
- It was tested on a separate database: upgrade, downgrade, upgrade again, with legacy rows converted correctly.
- It is applied to `energiq_db`; the current revision is `0003_integrity_and_recovery`.
- **Data note:** at your request (13 Nov) all non-admin records were removed. Only the seeded administrator remains. A `pg_dump` backup was taken first and is in the session scratchpad, outside the project.

## 3. The four modules

### Module 1: JWT authentication and sessions

- **Tokens:**
  - Access tokens last 15 minutes and refresh tokens 7 days.
  - Each carries `typ`, `iss`, `aud`, `jti` and `sid` claims, and the claims are required on decode, so an access token cannot be used as a refresh token or the other way round.
  - Both are HttpOnly cookies with `SameSite=Lax`, and `Secure` can be switched on in `.env`. The refresh cookie is scoped to `/api/auth`.
- **Server-side sessions:**
  - Every protected request checks the `auth_sessions` row and that the account is `ACTIVE`.
  - Logout, password change, password reset, deactivation and admin suspension revoke sessions immediately.
- **Refresh rotation:**
  - The refresh token rotates on every use.
  - The previous token stays valid for a 30-second grace window. After that, presenting it is treated as theft and revokes the whole session.
  - The frontend sends only one refresh request at a time, even across tabs (Web Locks).
- **CSRF protection:**
  - Requests that change data must come from an allowed origin and carry `X-Requested-With: EnergiQ`.
  - CORS is limited to the frontend origins.
- **Login:**
  - Response time is equalised (a dummy Argon2 check runs for unknown emails).
  - Suspended and deactivated accounts get exactly the same response as a wrong password.
  - Rate limits apply per IP and per email.
- **Role checks** happen in the backend: admin routes require `ADMIN` and building/bill routes require `USER`.
- **Multi-tab root cause:**
  - All tabs share one cookie jar, but each tab kept its own in-memory copy of the user. After signing in as someone else in one tab, the other tabs kept showing the old role until refreshed.
  - Fix: login, logout and restore are broadcast to other tabs (BroadcastChannel), and each tab re-checks the session with the server when it becomes visible again.
  - Two different accounts at the same time require separate browser profiles.
- **Configuration:** `SECRET_KEY` is validated at startup. The hardcoded database password is gone from `alembic.ini` and `config.py`.

### Module 2: Forgot password

- **Flow:** `/forgot-password` asks for the email, then the 6-digit code, then the new password and its confirmation.
- **Codes:**
  - Generated with `secrets` and stored as an HMAC bound to the user and the purpose.
  - Expire after 10 minutes, are single-use and allow 5 attempts.
  - Requesting a new code invalidates the old one.
  - Resends have a 60-second cooldown, a limit of 5 per hour, and per-IP and per-email rate limits.
- **No account enumeration:** the response is the same whether or not the email exists.
- **SMTP failures** return a clear 503 and the stored code is removed. Delivery is never reported as successful when it failed.
- **Completing a reset** requires the single-use reset token issued after the code is verified. It applies the registration password policy, revokes all sessions, and the old password stops working.

### Module 3: Account restoration

- **Who can restore:** only accounts the owner deactivated. Suspended accounts cannot use this flow.
- **Entry points:**
  - The "Restore a deactivated account" link on the sign-in page.
  - Signing up with a deactivated email returns `ACCOUNT_DEACTIVATED` and offers restoration.
  - Login itself never reveals the account status or reactivates the account.
- **Consent and verification:** `/restore-account` asks for an explicit consent checkbox, then the email code, then a new password.
- **Separate purpose:** restoration uses `ACCOUNT_RESTORE` codes and endpoints. A password-reset code cannot restore an account, and the reverse is also true; tests cover both.
- **Data preserved:** the same user row (same id) is restored, with all buildings and bills. Tests compare the data before and after and check for duplicates.
- **Admin role:** the admin can **send the restoration email** (the action is logged), but cannot change a `DEACTIVATED` status.

### Module 4: Bill download

- **Previous handling:** no PDFs were stored. Uploaded files lived in a temporary file and fetched files in a temporary directory.
- **Design** (agreed with you): `GET /api/bills/{id}/download` does the following:
  1. Checks authentication and ownership (another account's bill returns 404).
  2. Allows only the latest full bill (`409 ORIGINAL_UNAVAILABLE` for history rows and older months).
  3. Fetches the PDF from PITC in memory.
  4. **Checks the PDF**: its Customer ID must match the building and its month must match the bill. If the portal now shows a newer month, it returns `409 NEWER_BILL_AVAILABLE`. A document that cannot be verified returns 502, and portal failures return 503 or 404.
  5. Streams the PDF with `application/pdf`, `no-store`, `nosniff` and a filename such as `EnergiQ_FESCO_2026-10_ending-1234.pdf`, which shows only the last 4 digits of the ID.
- **Storage:** nothing is written to disk or the database, and no file paths are accepted from the client.
- **UI:** a Download PDF button appears in the bill table, the bill detail page and the dashboard. Rows that can't be downloaded explain why.
- **Export:** a CSV export of bill history is generated by the app from stored data and is clearly separate from provider PDFs.

## 4. Other improvements

- **Retrieval:**
  - Runs as a background job after a building is registered; registration always succeeds.
  - Chromium runs are capped by a semaphore (2 at a time), with one retry for network errors.
  - The browser and context are closed in `finally` blocks and the PDF never touches disk.
  - Clear errors cover not-found, timeout, portal-changed and browser-missing cases.
  - Jobs interrupted by a server restart are marked failed at startup.
  - Duplicate concurrent jobs are prevented with a row lock and status check.
- **Extraction:**
  - Uses the left-to-right bank-stamp section and the payment-code line, cross-checking billing month, payable amount, due date and after-due amount between their copies.
  - Bills whose copies disagree are rejected.
  - Also rejected: provider mismatches, Customer ID mismatches, implausible values, damaged files and text-less PDFs.
  - The history parser handles status codes, months with no payment and a space before the year.
- **Storage:** one transaction per ingestion with a building row lock. A full bill upgrades a history row; history rows never overwrite. Each attempt is logged.
- **Buildings:**
  - The provider and Customer ID cannot change once bills exist, because the bills belong to that connection.
  - Duplicate meters return 409 with a clear message.
  - Validation happens on both the client and the server.
- **Dashboard and analytics:**
  - All values are computed from stored bills: latest bill and change, 12-month average and total, average PKR per kWh, and a building comparison table.
  - Charts show the year on each month label.
  - Carbon, forecasting and anomaly detection are clearly marked as future phase.
- **Simulator:**
  - Uses the latest bill or the 12-month average as baseline, with usage reduction, days applied and tariff change as inputs.
  - Shows the formula, has reset with confirmation, and the dead "Save" button is removed.
- **Admin:**
  - Live statistics.
  - Suspend and lift-suspension actions with confirmations.
  - Restoration email.
  - Buildings page added to the navigation, with masked Customer IDs.
  - Searchable activity logs that show the acting administrator.
  - A real system status page (database latency and migration, SMTP, Chromium, 24-hour retrieval stats).
  - A read-only configuration page.
- **Frontend:**
  - All fabricated data and dead controls removed.
  - Real notifications built from retrieval attempts.
  - Confirm dialogs replace `window.confirm` and `alert`.
  - Phone layout fixed: tables now scroll inside their card instead of widening the page.
  - Accessibility labels added, and the API port fixed.
- **Errors:** every API error has the shape `{"detail":{"code","message"}}`, and validation errors are readable. Database outages return 503, and stack traces never reach the client.

## 5. Test results

| Area | Result |
|---|---|
| Backend automated suite (`pytest`, 55 tests: auth/sessions 16, recovery 13, buildings/bills/extraction/download/isolation 21, admin 5) | **PASSED** (55/55) |
| Migration up → down → up on a test database, plus the duplicate-constraint check | **PASSED** |
| Live PITC retrieval (real Chromium) for FESCO and LESCO; correct values and 12 history months each; no Chromium processes left running | **PASSED** |
| Live workflow 1: register → building → background retrieval → dashboard → history → **real PDF download** (1.5 MB, correct month and filename) | **PASSED** |
| Live workflow 4: admin login → user list → suspend (user's session rejected, user hits admin API → 401) → lift → activity logs | **PASSED** |
| Real frontend driven by Playwright: every user and admin page renders with no runtime errors; login error; simulator updates; client-side Customer ID validation; tabs follow logout and login in another tab; admin redirected away from user pages; phone width (375 px) has no horizontal overflow | **PASSED** |
| `tsc --noEmit` and `next build` (31 routes) | **PASSED** |
| Workflows 2 and 3 with a **real email** (forgot password, restoration) | **NOT TESTED live.** Fully covered by automated tests with a fake mailbox; SMTP sign-in to Gmail was verified earlier. Needs one manual run with a real inbox |

## 6. Known limitations

- PITC publishes only the current bill, so older original PDFs cannot be downloaded. Uploaded PDFs are deliberately not kept.
- PITC bill lookup is public by Customer ID. EnergiQ cannot prove that a user owns a connection; it only guarantees that each connection belongs to one account. During testing, a made-up LESCO ID (`1234567`) turned out to be a real connection. Its bill was deleted right away.
- Rate limits are kept in memory. That is fine for the single API process used here; it would need a shared store if the API ran as several processes.
- When email delivery fails, the API returns 503 only for accounts that exist, which reveals that the account exists in that rare case. This is accepted so that delivery failures are never hidden.
- Logged-out visitors see a few expected `401` entries in the browser console from the session check.
- Docker, GitHub, Pandas/NumPy analytics, carbon estimates, forecasting, anomaly detection, recommendations, reports and the AI Copilot are deferred or future phase.

## 7. Next steps

1. Test forgot password and account restoration once with a real inbox.
2. Before any GitHub push: confirm `.env` and `backend/tests/fixtures/private/` are ignored, and rotate any secret that was ever shared.
3. Docker: update the Dockerfiles to run `alembic upgrade head` and use the new environment variables.

## 8. Update (15 Nov 2026)

- **Restore account checks the email first.** Instead of always moving to the code step, `POST /api/auth/restore/request` now returns a clear error before anything is sent:
  - no EnergiQ account uses the email (404);
  - the account is already active (409);
  - the account was suspended by an administrator (403, with the support address);
  - a code was sent less than a minute ago (429).
  Only owner-deactivated accounts receive a code. This deliberately shows whether an email is registered, as sign-up already does. Rate limits still apply.
- **Forgot password checks the email first** in the same way: no account (404), deactivated (409, with a button to restore it instead), suspended (403, with the support address), the administrator account (403, its password is set in `.env`), or a code sent less than a minute ago (429). Only active user accounts receive a reset code.
- **Replies go to support:** every email carries a `Reply-To` header with the support address, so a user who clicks Reply reaches support rather than the sending Gmail account.
- **Account emails** are sent in the background after the action. A delivery failure is logged and never blocks the action:
  - welcome email on registration (getting started steps and support contact);
  - confirmation when a user deactivates their account (with the restore link);
  - suspension notice when an administrator suspends an account, with the standard reason (an acceptable use breach);
  - notice when the suspension is lifted;
  - security notice when the password is changed in Settings or reset with an email code (added 7 Dec 2026);
  - "welcome back" confirmation when an account is restored (added 7 Dec 2026).
- **Support contact:** a new `SUPPORT_EMAIL` setting defaults to the sending Gmail address. It appears in every email, on the Help page (with an email button) and in the suspended-account message. `GET /api/support` exposes it.
- **Admin suspend dialog** shows the exact reason the user will receive.
- **Tests:** 58 backend tests pass (5 new).

## 9. Final audit (30 Nov 2026)

See [AUDIT_REPORT.md](AUDIT_REPORT.md).
- 79 backend tests pass.
- The PITC portal now requires a CAPTCHA: automatic retrieval and original-PDF download are blocked, detected and explained to users, and upload works.
- Fixed:
  - a slow memory leak from shared exception objects;
  - unbounded rate-limiter memory;
  - a 500 error on simultaneous registration;
  - model/migration drift (one index);
  - missing CORS headers on server errors;
  - real Customer IDs in committed test code.

## 10. Retrieval with the PITC CAPTCHA (30 Nov 2026)

- **Guided upload (Option B):** "Upload PDF" opens a guide with the Customer ID (with a copy button), an "Open portal" button and the steps to save the bill as a PDF.
- **Interactive retrieval (Option A):** "Retrieve bill", "Download PDF" and the step right after adding a building open a dialog with the portal's own picture code. The user types it; EnergiQ never reads it.
- **Session manager:** `services/portal_sessions.py` runs one dedicated worker thread that owns Chromium.
  - Each portal session is an isolated browser context with one session per user.
  - Sessions close after success, cancellation, 5 wrong codes or 3 minutes of inactivity.
- **Endpoints** (in `routers/retrieval.py`):
  - `POST /api/buildings/{id}/retrieval-session`
  - `POST /api/bills/{id}/download-session`
  - `POST /api/retrieval-sessions/{sid}/submit`
  - `POST /api/retrieval-sessions/{sid}/refresh`
  - `DELETE /api/retrieval-sessions/{sid}`
- **Same pipeline:** retrieved bills go through the same extraction and validation as uploads. Downloads are verified (Customer ID and month) and never stored.
- **Building creation** no longer starts a background retrieval, because it cannot pass the CAPTCHA. The dialog opens instead.
- **Verified:**
  - Live portal: the picture is captured, a wrong code gives a new picture, refresh works, sessions belong to their user and cancel works, and no Chromium is left running.
  - A full browser run of the dialog, the upload alternative and the download dialog.
  - Real Chromium against a local imitation of the portal, including the correct-code path.
  - 91 backend tests pass.
- **Real portal, correct code:** verified by Haris on 30 Nov 2026, for both LESCO and FESCO, covering retrieval and original-PDF download through the CAPTCHA dialog.
- **Portal reliability:** on 30 Nov the PITC portal was intermittently timing out and returning 503, so opening a session now retries up to 3 times (commit `8dd83ef`).

## 11. Second audit and reorganisation (30 Nov 2026)

See [AUDIT_REPORT.md](AUDIT_REPORT.md), "Second audit".
- The unused non-interactive retrieval path was removed, so all retrieval goes through the portal session manager.
- Dead code was removed and cross-module helper names made public.
- Reports moved to `docs/` and the legacy script to `docs/reference/`.
- 88 backend tests pass, the frontend builds, and the changed screens were smoke-tested in a browser.
- **Unused files removed:**
  - `frontend/public/energiq-mark.png` (unused logo);
  - the unreachable `/reports/[id]` preview page;
  - the original `legacy_lesco_fetcher.py` prototype, which is superseded by the portal session manager and still in git history (commit `de5912d`).
