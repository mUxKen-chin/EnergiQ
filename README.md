<p align="center">
  <img src="frontend/public/energiq-logo.png" alt="EnergiQ" width="180">
</p>

<p align="center">
  <b>Track, understand and plan your electricity bills — for every building you own.</b><br>
  A final-year BSCS project for LESCO and FESCO consumers in Pakistan.
</p>

<p align="center">
  <a href="https://github.com/mUxKen-chin/EnergiQ/actions/workflows/ci.yml"><img src="https://github.com/mUxKen-chin/EnergiQ/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/Next.js-15-000000?logo=nextdotjs" alt="Next.js 15">
  <img src="https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=black" alt="React 19">
  <img src="https://img.shields.io/badge/TypeScript-5-3178C6?logo=typescript&logoColor=white" alt="TypeScript">
  <img src="https://img.shields.io/badge/FastAPI-Python%203.12-009688?logo=fastapi&logoColor=white" alt="FastAPI">
  <img src="https://img.shields.io/badge/PostgreSQL-18-4169E1?logo=postgresql&logoColor=white" alt="PostgreSQL">
  <img src="https://img.shields.io/badge/Playwright-Chromium-2EAD33?logo=playwright&logoColor=white" alt="Playwright">
  <img src="https://img.shields.io/badge/license-MIT-blue" alt="MIT license">
</p>

---

EnergiQ is a web application for Pakistani electricity consumers (LESCO and FESCO). It tracks bills, consumption and costs for one or more buildings. Bills are retrieved from the official PITC portals (`bill.pitc.com.pk/lescobill`, `/fescobill`) with Playwright + Chromium, with the user typing the portal's picture code. Guided PDF upload is the alternative, and both paths share one extraction and validation pipeline (pdfplumber).

**Stack:** Next.js 15 / React 19 / TypeScript · FastAPI · PostgreSQL + SQLAlchemy 2 + Alembic · Playwright (Chromium) · pdfplumber · Argon2 · JWT in HttpOnly cookies.

See [docs/PROJECT_STATUS.md](docs/PROJECT_STATUS.md) for the implementation report and known limitations, and [docs/AUDIT_REPORT.md](docs/AUDIT_REPORT.md) for the code audits and test results.

## Screenshots

<table>
  <tr>
    <td width="50%"><img src="docs/screenshots/dashboard.jpg" alt="Dashboard"><p align="center"><b>Dashboard</b> — latest bill, units, 12-month averages and trends</p></td>
    <td width="50%"><img src="docs/screenshots/bill-history.jpg" alt="Bill history"><p align="center"><b>Bill history</b> — every stored month, CSV export, PDF download</p></td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/screenshots/analytics.jpg" alt="Energy analytics"><p align="center"><b>Energy analytics</b> — bill, consumption and cost-per-unit trends</p></td>
    <td width="50%"><img src="docs/screenshots/simulator.jpg" alt="What-If simulator"><p align="center"><b>What-If simulator</b> — how using less, or a tariff change, affects a bill</p></td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/screenshots/buildings.jpg" alt="My buildings"><p align="center"><b>My buildings</b> — one card per electricity connection</p></td>
    <td width="50%"></td>
  </tr>
</table>

<sub>Screenshots use a real account; the Customer ID and email address are replaced with placeholders.</sub>

## Features

- **Many buildings per account.** Each building is one LESCO or FESCO connection with its own Customer ID and bill history.
- **Bill retrieval from the official portal.** EnergiQ opens the PITC bill portal in a headless browser and shows its picture code; the user types it and the latest bill plus its 12-month history are saved.
- **Guided PDF upload** as the alternative, using the same extraction and validation as retrieval.
- **Original bill download** of the latest bill, fetched on demand and never stored.
- **Dashboard and analytics** built only from stored bills: payable amounts, units, cost per unit and month-to-month changes.
- **What-If simulator** for "use 10% less" or "tariff goes up 15%" scenarios, with the formula shown.
- **Secure accounts.** Argon2 passwords, HttpOnly JWT cookies with session rotation, email codes for password reset and account restoration, rate limiting and CSRF protection.
- **Administration.** User management with suspension reasons, retrieval logs and a system-status page.
- **Planned for a later phase** (shown as "Coming soon", not implemented): AI energy copilot, anomaly detection, recommendations and reports.

## Team

| Member | GitHub | Main areas |
|---|---|---|
| Haris Bhatti (team lead) | [@mUxKen-chin](https://github.com/mUxKen-chin) | Project setup, database and migrations, accounts and security, application shell and sign-in pages, integration, emails |
| M. Tayyab Rasheed | [@M-Tayyab-Rasheed](https://github.com/M-Tayyab-Rasheed) | Bill PDF extraction, bill storage, buildings API, PITC portal retrieval, building and bill pages |
| Suleman | [@f230626-ship-it](https://github.com/f230626-ship-it) | Administration API and screens, dashboard, analytics and simulator, profile and settings, regression tests, code audit |

## Requirements

- Python 3.12, Node.js 22+, PostgreSQL 15+ (developed on PostgreSQL 18).
- Internet access for live bill retrieval and for sending email codes.

## Configuration (`.env` in the project root)

Copy `.env.example` to `.env` and fill in the values. Never commit `.env`.

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | e.g. `postgresql+psycopg://postgres:<password>@localhost:5432/energiq_db` (required) |
| `SECRET_KEY` | Random value of 32 characters or more; the API refuses to start without it. Generate one with `python -c "import secrets; print(secrets.token_urlsafe(48))"` |
| `FRONTEND_URL` | `http://localhost:3000` (CORS, CSRF origin check and the links in emails) |
| `COOKIE_SECURE` | `false` for local HTTP, `true` behind HTTPS |
| `ADMIN_EMAIL`, `ADMIN_PASSWORD` | The administrator account created by `python -m app.seed_admin` |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM_EMAIL`, `SMTP_USE_TLS` | Email delivery for password-reset and account-restoration codes (for Gmail: `smtp.gmail.com`, port 587, an App Password) |
| `SUPPORT_EMAIL` | Address(es) shown to users for help in emails and on the Help page, comma-separated; empty means `SMTP_FROM_EMAIL` |
| `LESCO_API_TIMEOUT` | Portal page timeout in seconds (both providers), default 75 |
| `UPLOAD_MAX_MB` | Maximum PDF upload size, default 10 |
| `MAX_PORTAL_SESSIONS`, `PORTAL_SESSION_MINUTES`, `PORTAL_CAPTCHA_ATTEMPTS` | Interactive retrieval: open portal sessions allowed at once (default 3, one per user), inactivity timeout (default 3 minutes), wrong picture codes allowed (default 5) |

The frontend reads `NEXT_PUBLIC_API_URL` and defaults to `http://localhost:8000/api`.

## Run locally (Windows PowerShell)

1. Start PostgreSQL (Windows service `postgresql-x64-18`) and create the `energiq_db` database once.
2. Backend:

   ```powershell
   cd backend
   python -m venv .venv            # first time only
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt # first time only
   python -m playwright install chromium   # first time only
   alembic upgrade head            # applies database migrations
   python -m app.seed_admin        # creates the administrator from .env (safe to rerun)
   uvicorn app.main:app --port 8000
   ```

3. Frontend (second terminal):

   ```powershell
   cd frontend
   npm ci        # first time only
   npm run dev   # http://localhost:3000
   ```

4. Open http://localhost:3000. API docs (Swagger) are at http://localhost:8000/docs and the health check is at http://localhost:8000/health.

Users and the administrator share the same sign-in page. The backend decides the role, and public registration only creates user accounts.

## Tests

```powershell
cd backend
pip install -r requirements-dev.txt
python -m pytest tests -q
```

- Tests use a separate database, `energiq_test` (or `TEST_DATABASE_URL`), and never touch `energiq_db`. Create it once with `CREATE DATABASE energiq_test;`.
- Email and the PITC portal are replaced with in-memory fakes.
- The extraction tests use two real bills in `backend/tests/fixtures/private/` (`lesco_sample.pdf`, `fesco_sample.pdf`) and their Customer IDs in `sample_ids.json` (`{"LESCO": "...", "FESCO": "..."}`). That folder is git-ignored because it contains personal data. Without the files, those tests are skipped.
- `alembic check` confirms the models match the migrations.
- The frontend is checked with `npx tsc --noEmit` and `npm run build`.
- GitHub Actions runs the backend tests (against a PostgreSQL service) and the frontend type check and build on every push and pull request; see `.github/workflows/ci.yml`.

## Key behaviour

- **Customer IDs:** LESCO has 7 digits and FESCO has 10. A provider + Customer ID pair can be registered to only one account. Connections belonging to a deactivated account stay reserved for it.
- **Retrieval:** the PITC portal shows a picture code (CAPTCHA) before it shows a bill. When a user chooses **Retrieve bill** (it also opens right after adding a building), the backend opens the portal in Chromium and fills in the Customer ID. The portal's picture is shown in EnergiQ, the **user types the code**, and the backend submits it in that same portal session. A wrong code brings a new picture; a correct one stores the bill and its 12-month history. EnergiQ never reads the code itself. If the portal stops asking for a code, the same flow completes without the picture step. **Upload PDF** is always available as a guided alternative (copy the Customer ID, open the portal, save the bill as a PDF, upload it).
- **Bills:** each bill stores the billing month, units, current bill, payable within and after the due date, and the due date. The 12-month history table printed on the bill is stored as `HISTORY` rows. History rows never overwrite a full bill, and the same month is never stored twice.
- **Download:** only the latest full bill can be downloaded, because PITC publishes only the current bill. It uses the same picture-code step, is checked against the stored month and Customer ID, and is streamed to the user. No PDF is ever stored.
- **Accounts:**
  - `ACTIVE`: normal account.
  - `INACTIVE`: suspended by an administrator, who can lift the suspension.
  - `DEACTIVATED`: deactivated by the owner. Only the owner can restore it, through an email code. An administrator can only *send* the restoration email.
  - Users receive emails when they register (welcome), deactivate their account ("sorry to see you go", with the restore link), change or reset their password (security notice), restore their account (welcome back), are suspended by an administrator (with the reason) and when a suspension is lifted. A failed informational email never blocks the action.
  - Restore account and Forgot password both check the email first and say clearly when no account uses it, or when the account is in the wrong state (active, deactivated or suspended). Codes go only to owner-deactivated accounts (restore) or active accounts (reset).
  - Sign-in returns the same "Invalid email or password." for wrong credentials and for suspended or deactivated accounts.

## Project layout

```text
backend/app/
  main.py            app, CSRF + security headers, error handlers
  routers/           auth.py (accounts, sessions, reset, restore), buildings.py (buildings, upload, bills, dashboard),
                     retrieval.py (picture-code retrieval and download), admin.py
  services/          portal_sessions.py (Chromium sessions on the PITC portal), bills.py (PDF extraction and validation),
                     ingestion.py (bill storage), otp.py, email.py, notifications.py, ratelimit.py
  models.py, schemas.py, security.py, serializers.py, constants.py, config.py, seed_admin.py
backend/migrations/  Alembic (0001 initial, 0002 account lifecycle, 0003 integrity & recovery)
backend/tests/       pytest suite (fixtures/private/ is git-ignored)
frontend/app/        Next.js routes ((user)/ and admin/ shells, auth pages)
frontend/src/        components, features (one folder per screen), lib (api, types, format), state
docs/                implementation report, audit report, README screenshots
.github/             CI workflow (backend tests, frontend type check and build), pull request template
```

## License

Released under the [MIT License](LICENSE).
