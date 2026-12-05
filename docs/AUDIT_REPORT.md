# EnergiQ — Final code audit (30 Nov 2026)

Baseline: commit `ba4d84a` (working application). The audit was conservative. No UI redesign, no new features and no database schema changes. The development database was never reset or modified, and every test that changes data used the separate `energiq_test` database.

## 1. Overall health

The application is in good shape: the architecture is consistent, the code is typed, and the test suite is extensive. One **external** change breaks a core feature: since mid-to-late November 2026 the PITC bill portal shows a **CAPTCHA** on its search form, so automatic bill retrieval and original-PDF download no longer work. EnergiQ now detects this and points users to PDF upload, which still works fully. A product decision on retrieval is needed (section 9).

## 2. Checks executed and results

| Check | Result |
|---|---|
| Backend automated tests (`pytest`, 79 tests; 59 before the audit + 20 added) | **Tested, passed** (79/79) |
| Models vs migrations (`alembic check`), plus a new automated drift test | **Tested, passed** after the fix in B4 (one index mismatch found) |
| Migration head / current revision (dev DB) | **Passed**: single head `0003_integrity_and_recovery`, applied |
| Backend import and startup | **Passed** |
| Unused imports (backend, AST scan) | **Found 3** and fixed; the other matches were intentional |
| Frontend type check (`tsc --noEmit`, plus `--noUnusedLocals --noUnusedParameters`) | **Passed**, nothing unused |
| Frontend lint | **Not run**: ESLint is not configured, and adding it would add dependencies |
| Frontend production build (`next build`) | **Passed** |
| Frontend scan (debug logs, `any`, unsafe HTML, unused files) | **Passed**; one brand image is unused and kept |
| Live smoke test in a real browser (health; sign-in error; forgot password and restore with an unknown email; admin dashboard, system status and users; admin redirected away from 4 user pages; logout and session revoked) | **Tested, passed**; no page errors |
| Live PITC retrieval, LESCO and FESCO | **Tested, failed (external)**: the portal now requires a CAPTCHA. Now **detected and reported** correctly; no Chromium processes left running |
| Real email delivery to an inbox | **Not tested** by me (SMTP sign-in was verified earlier; the email content and the Reply-To header are tested with a fake mailbox) |

Features covered by the automated tests:
- **Accounts and sessions:** registration and login, Argon2 hashing, JWT access/refresh separation, refresh rotation with grace window and reuse detection, expiry, tampering, logout and revocation, CSRF.
- **Recovery and lifecycle:** suspension, deactivation, restoration with preserved data, forgot password (all error branches, attempt limits, expiry, cooldowns, separate code purposes), welcome/deactivation/suspension emails and Reply-To.
- **Buildings and bills:**
  - Building rules: Customer ID validation, uniqueness across accounts, meters reserved for deactivated accounts, deletion.
  - Ingestion: retrieval success and failure, the CAPTCHA case, upload (valid, wrong provider, corrupted, non-PDF, too large), extraction of both real sample bills, history parsing variants, no duplicates, history never overwriting a bill, a full bill upgrading a history row.
  - Download: success, unavailable cases, a newer bill on the portal, portal errors, CAPTCHA.
- **Data and admin:**
  - Isolation between accounts on every building and bill endpoint.
  - Dashboard figures and empty states.
  - Notifications.
  - Admin access and roles, suspension rules, restoration email, logs, search escaping, building registry masking.
  - Stale and interrupted retrieval jobs.

Not covered by automated tests: frontend component tests (none exist) and the What-If calculation, which was checked manually earlier (it is a pure client-side formula).

## 3. Findings and actions

### A. Critical

| # | Finding | Action |
|---|---|---|
| A1 | **PITC portal now has a CAPTCHA** (external). Automatic retrieval printed the search form and reported the misleading "Customer ID could not be found". The same applies to original-PDF download. | **Fixed what can be fixed:** the CAPTCHA is detected before searching, and users get a clear message that suggests Upload PDF (download gets its own message). Verified live and with 3 new tests. EnergiQ does not try to get past the CAPTCHA. Retrieval itself needs a decision (section 9). |
| A2 | **Personal data in committed files:** the two real Customer IDs were hard-coded as test defaults, and their last 4 digits appeared in two assertions and in PROJECT_STATUS.md. | **Fixed:** the IDs now load from the git-ignored `backend/tests/fixtures/private/sample_ids.json`, next to the sample PDFs; assertions are derived from the IDs. **Git history still contains them**, together with the old database password (commit `de5912d`), so this must be handled before publishing (section 9). |

### B. Important (reliability / correctness)

| # | Finding | Action |
|---|---|---|
| B1 | Failed logins and wrong verification codes re-raised **one shared exception object**, whose traceback grew on every raise (measured: 2,000 frames after 1,000 failures). This is a slow memory leak. | Fixed with a new exception per raise (`invalid_login()`, `invalid_code()`); regression test added. |
| B2 | The rate limiter **never forgot keys** (one per IP/email), so memory grew without bound. | Fixed: idle keys are swept every 1,000 hits; test added. |
| B3 | Two simultaneous registrations with the same email caused a **500** (unhandled unique-constraint error). | Fixed: returns 409 "An account with this email already exists."; test added. |
| B4 | **Model/migration drift:** the `ix_users_email` index exists in the database but was not declared in the model. | Fixed in the model only (no database change); automated drift test added. |
| B5 | Unexpected **500 errors had no CORS headers**, so the browser showed "Cannot reach the EnergiQ server" instead of the real message. | Fixed for allowed origins; test confirms the headers are present and no internal details leak. |
| B6 | The **login-page carousel screenshots** still show features that do not exist, such as "Predicted Next Bill", carbon emissions, an efficiency score, recommendations and "DEMO DATA". The captions were corrected earlier; the images were not. | **Not changed** (it would mean replacing UI assets). Proposed fix in section 9. |

### C. Minor

| # | Finding | Action |
|---|---|---|
| C1 | Unused imports: `seed_admin.py` (`Base`, `engine`) and a test file. | Removed. |
| C2 | The unused brand image `public/energiq-mark.png`. | Kept, because it is a brand asset. |
| C3 | Alembic prints each log line twice (logging configured twice). | Left: cosmetic only. |
| C4 | `LESCO_API_TIMEOUT` also applies to FESCO. | Left (documented), because renaming would break existing `.env` files. |
| C5 | The administrator cannot change their password from the UI, and editing `ADMIN_PASSWORD` does not update an existing admin (the seed only creates). | Left; documented. Changing it would be a feature change. |

### D. Optional / outside the current scope
- Add ESLint and frontend component tests.
- Use a shared rate-limit store if the API ever runs as several processes.
- Use a case-insensitive email index (lookups use `lower(email)`; irrelevant at the current scale).

## 4. Security review summary

| Area | Result |
|---|---|
| Secrets in the working tree | None: `.env`, the sample PDFs and the sample IDs are git-ignored; `.env.example` has placeholders only |
| Secrets in git history | **Present** (old database password and Customer IDs): see section 9 |
| Passwords | Argon2id, never logged or returned; a single policy everywhere |
| Sessions | Typed JWTs with iss/aud, HttpOnly cookies, server-side sessions, rotation with reuse detection; **tested** |
| Authorization and isolation | Backend-enforced roles; another account's data returns 404; **tested** on every endpoint |
| SQL injection | All queries go through SQLAlchemy with bound parameters; admin search escapes `%`/`_`; **tested** |
| CSRF / CORS | Origin check plus required header; CORS limited to frontend origins; **tested** |
| Files | Upload checks size, type and signature and never stores the file; download accepts no paths and stores nothing |
| Logs | No passwords, codes or tokens are logged; email bodies are not logged |
| Enumeration | Forgot password and restore now reveal whether an email is registered. This was a deliberate product decision (15 Nov), and rate limits apply |

## 5. Files changed in the audit
- **Backend app:** `routers/auth.py`, `routers/buildings.py`, `services/otp.py`, `services/ratelimit.py`, `services/bills.py`, `models.py`, `main.py`, `seed_admin.py`.
- **Tests:** `tests/conftest.py`, `tests/test_buildings_bills.py`, `tests/test_recovery.py`, new `tests/test_audit_regressions.py`.
- **Docs:** `PROJECT_STATUS.md`, `README.md`, this report.
- **Not changed:** frontend code (no defects found), the database and the migrations.

## 6. Remaining limitations
1. Automatic retrieval and original-PDF download are blocked by the PITC CAPTCHA. Upload works.
2. Git history contains the old database password and the real Customer IDs.
3. Real email delivery has not been verified with an inbox in this audit.
4. The login carousel screenshots overclaim features (B6).
5. There is no frontend linting or frontend test suite.

## 7. Readiness
- **Academic evaluation:** ready, provided the CAPTCHA situation is explained honestly to the panel and demonstrated through PDF upload. Your database's existing bills (retrieved before the change) still show the full dashboard, analytics and history.
- **GitHub collaboration:** **not yet**. First resolve the git-history exposure (section 9). The code itself is in a clean, tested state for team work.

## 8. How to rerun the checks

```powershell
cd backend ; python -m pytest tests -q ; alembic check
cd ..\frontend ; npx tsc --noEmit ; npm run build
```

## 9. Decisions needed from you
1. **Retrieval with the CAPTCHA.** Options:
   - Keep upload-only for now, with automatic retrieval reported as blocked (current behaviour).
   - Build a user-assisted flow: EnergiQ shows the portal's CAPTCHA image and **the user** types it. This needs your approval and a check that PITC allows it.
2. **Git history before publishing.** Recommended: create a fresh repository from the current files (a single clean first commit), so the old password and the IDs never reach GitHub. Rotate the PostgreSQL password regardless. Rewriting history is destructive, so I have not done it.
3. **Login carousel.** Replace the 5 screenshots with real screenshots of the current app, or remove the slides that show unimplemented features.

## Addendum (30 Nov 2026, after the audit): CAPTCHA handling built

The decision in section 9.1 was to do both options, so both are built. See PROJECT_STATUS.md section 10.
- Automatic retrieval and original-PDF download work again, with the user typing the portal's picture code.
- Guided upload is the always-available alternative.
- Backend tests: 91 passing (12 new for the interactive flow, including real Chromium against a local imitation of the portal).
- **Real portal, correct code:** verified by Haris on 30 Nov 2026 for LESCO and FESCO, both retrieval and PDF download.
- **PITC outages:** the portal was intermittently unavailable (timeouts and HTTP 503), so session start now retries up to 3 times.

---

# Second audit (30 Nov 2026, after the CAPTCHA work)

Scope: the whole project again, with a focus on code added since the first audit (interactive retrieval, guided upload, portal retries, dismissible status) and on repository organisation. Same rules: preserve behaviour, change only with a technical reason, and use the test database for anything that changes data.

## Results

| Check | Result |
|---|---|
| Backend tests | **Passed**: 88/88 (4 tests that only covered the removed path were dropped; the rest moved to the session flow) |
| `alembic check` (models vs migrations) | **Passed**: no drift |
| Unused imports / unreferenced backend code (scripted scan) | **Clean** after fixes |
| Frontend strict type check (`--noUnusedLocals --noUnusedParameters`) and `next build` | **Passed** |
| Browser smoke test on a separate copy against the test database | **Passed**, no page errors: onboarding dialog with the live LESCO picture; Retrieve; guided upload (13 records); status-line dismiss; dashboard figures; download dialog; admin System Status |
| Chromium processes after stopping the servers | **0** |
| Development database | Untouched |

## Findings and changes

| Class | Finding | Action |
|---|---|---|
| B | **Two separate implementations of the PITC browser automation.** The original non-interactive path (`POST /buildings/{id}/fetch-bill`, `GET /bills/{id}/download`, background jobs, frontend polling) was no longer used by the app, only worked without a CAPTCHA, and lacked the outage retry. The new session manager already covers the no-CAPTCHA case. | **Removed** the old path (about 360 lines): `fetch_provider_pdf`/`_fetch_once`, the background job runner, both endpoints, the frontend polling and the busy states. Tests now use a fake session manager, which is the path the app really uses. Startup still clears any `PENDING`/`RUNNING` rows left by older versions. |
| B | If the browser worker exceeded its overall time limit, the request ended in a generic 500. | Now reported as "The bill portal took too long to respond" (`PORTAL_TIMEOUT`). |
| C | Unused code: `USER_ROLES`, `RETRIEVAL_IDLE` (backend); `latestBill`, `maskId` (frontend); the `MAX_CONCURRENT_RETRIEVALS` setting. | Removed. |
| C | Private helpers imported across modules (`_payload`, `_check_customer_id`). | Renamed to public names (`building_response`, `check_customer_id`). |
| C | Admin System Status counted background jobs that no longer exist. | Now shows the open portal sessions and their limit. |
| C | The repository root mixed reports and an old script with the apps. | Moved `PROJECT_STATUS.md` and `AUDIT_REPORT.md` to `docs/`, and `legacy_lesco_fetcher.py` to `docs/reference/`; README links and layout updated. |

## Reviewed and left unchanged
- **CAPTCHA flow security:** random 192-bit session IDs, ownership checked on every call, one session per user, rate limits on start/submit/refresh, the code and Customer ID never logged, the picture never stored.
- **One browser worker serves all portal sessions** (Playwright's threading rule). Users are served one after another while PITC is slow. This is acceptable at this scale and documented.
- **`components/data-display/BillTable` imports the download dialog** from `features/`. This is a small layering shortcut, kept because moving it would not simplify anything.

## Still open (unchanged from the first audit)
1. Git history contains the old database password and the real Customer IDs: start a fresh repository before publishing.
2. The login slideshow images show features that are not implemented.
