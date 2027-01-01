# examApp

## Project documentation

- [Functional requirements](REQUIREMENTS.md) — features and business rules
- [Technical architecture](ARCHITECTURE.md) — components, PostgreSQL schema and active Railway deployment
- [Changelog](CHANGELOG.md) — delivered features and verification history
- [Roadmap](ROADMAP.md) — pending enhancements and testing priorities
- [Development guidelines](AGENTS.md) — branch policy, security, tests and handoff

**Active hosted test environment:** [examApp on Railway](https://exam-frontend-production-612c1095.up.railway.app). Both application services deploy from `feature/role-based-login`; see the architecture document for details. Initial service readiness and login-screen checks passed; hosted authenticated and capacity testing are pending. Earlier test notes below describe historical development stages.

Simple examination app. The current release provides role-based authentication and account management.

## Simple Login — Role-Based Web Application

Next.js + React frontend, FastAPI backend and PostgreSQL database.

## Roles

| Feature | Admin | Teacher | Student |
| --- | --- | --- | --- |
| Sign in and out | Yes | Yes | Yes |
| View own dashboard | Yes | Yes | Yes |
| List user accounts | Yes | No | No |
| Create accounts (all three roles) | Yes | No | No |
| Manage subjects | Yes | Yes | No |
| Create/edit/publish exams | Yes | Yes | No |
| Public registration (student accounts only) | — | — | Yes |

The student dashboard includes timed exams and results. Admins and teachers have subject and exam authoring dashboards. Free exam set enrollment is supported; subscription and paid access are not implemented yet.

## Start on your computer

1. Install Docker Desktop and extract the project.
2. Open the project directory in a terminal. Copy `.env.example` to `.env` (Windows PowerShell: `Copy-Item .env.example .env`; macOS/Linux: `cp .env.example .env`).
3. Set `ADMIN_EMAIL` and your own `ADMIN_PASSWORD` (8–128 characters) in `.env`. Set `JWT_SECRET` to a long, random string (at least 32 characters). For example, generate one with Python: `python -c "import secrets; print(secrets.token_hex(32))"`. Keep these secrets private.
4. Run `docker compose up --build`.
5. Open http://localhost:3000; sign in with the administrator credentials you configured (email, or optional `ADMIN_USERNAME`).
6. Create teacher, student or additional admin accounts under **User management**. New accounts can sign in; the server determines their role.

The first admin is created automatically only if no admin exists. Changing the bootstrap password later does not reset an existing admin's password. You can clear the bootstrap password from the environment after the initial account exists. The initial password for each created account is set by the admin; no email, forced rotation or reset functionality is included yet.

API documentation: http://localhost:8000/docs.

## Existing database

If you ran version 1, keep using its original Compose project name and database volume to retain existing users. Alembic adopts the previous unversioned schema, adds a role column if missing (assigning existing users the student role), and adds an optional unique username without changing existing credentials. Choose a bootstrap admin email not belonging to an existing account. Back up the database before upgrading. Do not use `docker compose down -v` unless you want to delete all account data.

## API

- `POST /auth/login` — identifier (username or email) and password; legacy `email` and `username` request keys are also accepted
- `GET /auth/me` — authenticated user's actual database role
- `POST /auth/logout` — revokes the current login session and removes its cookie
- `GET /auth/session` — reports remaining idle time; does not renew the session
- `POST /auth/activity` — renews only a valid login on genuine input (five-minute idle window)
- `GET /admin/users` — admin-only account list
- `POST /admin/users` — admin-only account creation, with email, optional username, password and role
- `GET /health` — health endpoint

Unauthorized requests receive HTTP 401, authenticated non-admin users receive HTTP 403 on admin endpoints. The server derives the role from the authenticated account; an optional legacy role hint cannot elevate privileges. Passwords are hashed with Argon2. The signed session cookie is HTTP-only.

## Before production

This is a local development starter, not a complete production identity system. The Compose services bind to localhost; the PostgreSQL password is unchanged from version 1 for local volume compatibility. Rotate secrets, use HTTPS with secure cookies, use a maintained dependency lockfile and audit/update dependencies, add rate limits, session revocation, robust CSRF protection for your deployment, password reset/rotation, email verification, audit logging, pagination, account lifecycle management. Use a dedicated migration job and a single bootstrap process before starting multiple backend instances. Logout clears the browser cookie; it does not revoke a copied token.

## Automated checks

The frontend was successfully built with `npm run build`. The backend permission and upgrade smoke test uses an isolated SQLite database so it can run without starting PostgreSQL:

```bash
cd backend
python -m pip install -r requirements.txt httpx
python -m unittest discover -s tests -v
```

The smoke test covers authentication for all three roles, role mismatch, admin-only API permissions, duplicate users, password hashing, retained admin sessions, logout, and migration of existing users. PostgreSQL/Docker end-to-end testing must still be done on a Docker-enabled machine.

## Student examination module

Sign in as a student (create a student account from the administrator dashboard).
Use **My exams** to browse, read the two instruction screens, confirm the rules,
start/resume a timed attempt, navigate sections and questions, save choices,
flag/unflag for review, clear answers, submit, and review results. The display
uses a distinct examApp layout and supports narrow screens.

Local Docker Compose seeds the free **Sample test** (17 questions, 20 minutes, five sections: Maths, Reasoning, Cultural Heritage, Gujarati and English). Gujarati and English language-subject questions retain their original language in both exam modes; other questions have English and Gujarati versions. Set `SEED_DEMO_EXAM=false` before first launch to prevent sample data creation on an empty installation. Existing installations with the seven-question practice-01 sample receive the expanded practice-02 version once, preserving original question IDs, attempts and scores. Only the expanded sample is offered for new attempts using **Try sample test**; students with old attempts can review or resume them in My exams. Real question banks and
answer keys must not be committed to a public repository.

### Database schema

The existing `users` table is preserved. Alembic creates or upgrades these additional tables
on startup; a PostgreSQL deployment persists them in the same existing volume.

| Table | Purpose / relationships |
| --- | --- |
| `exams` | Title, duration, publication state and unique exam code |
| `exam_sections` | Ordered sections belonging to an exam |
| `exam_questions` | Ordered questions belonging to a section, single/multiple flag, decimal positive and negative marks, explanation |
| `exam_question_options` | Ordered answer options belonging to a question, correctness flag (server only during an attempt) |
| `exam_attempts` | Student/exam (unique pair), start/deadline/submission timestamps, current question, status and final decimal score |
| `exam_responses` | Unique attempt/question, visited/review flags, awarded marks and outcome |
| `exam_response_selections` | Selected option IDs for each response (supports multiple options; composite primary key) |

### Student API

All endpoints require an authenticated student; attempt IDs are scoped to their owner.

| Method | Endpoint |
| --- | --- |
| GET | `/student/exams` — published exams and your attempt status |
| POST | `/student/exams/{exam_id}/start` — `{"agreed":true}`; creates or returns the existing attempt |
| GET | `/student/attempts/{id}` — resume saved state; after submission includes result and solutions |
| POST | `/student/attempts/{id}/response` — question_id and optional selected_option_ids array / marked_for_review flag; omitted fields are unchanged |
| POST | `/student/attempts/{id}/submit` — finalize idempotently |

The backend stores a UTC deadline at start. Refresh, sign-out or client-clock changes
do not reset it. Each attempt read/write checks the deadline and refuses late edits.
A background task polls for expired attempts every two seconds and finalizes them
even without a browser connection. If the server is down, overdue attempts are
finalized after restart; only choices already persisted before the deadline count.
PostgreSQL row locks serialize attempt writes and finalization. The frontend
synchronizes its countdown with server time and saves selections immediately.

### Scoring and scope decisions

- One attempt per published exam; resume is not a retake.
- Exact selected-set match earns full positive marks. Any nonempty mismatch
  (including an incomplete multi-select answer) incurs that question's negative
  marks. Blank answers earn zero. A zero penalty is permitted. Final scores may
  be negative. Flagged answers are graded normally.
- Sections can be revisited freely; the whole exam has one timer and one final
  submission. Per-section locking and time limits are not included.
- The results show total and sectional marks, correct/incorrect/blank counts,
  accuracy over attempted questions, rank (ties share competition rank), and
  percentile (% of finalized attempts scoring strictly below the student).
  Rank and percentile update as more students finish. Solutions are returned
  only after the student's attempt is finalized.
- Subscriptions/assignments, retakes, question media, partial credit, per-question
  time tracking and exam proctoring are future features. Do not manually change
  published questions/options/marks while attempts exist. The staff dashboard
  uses draft editing, publication locking and duplication for a new exam.
- Run the existing automated check with `python -m unittest discover -s tests -v`
  from backend. It covers role restrictions, attempt ownership, one-attempt
  rule, saved/review state, option validation, single/multiple scoring, result
  access, deadline expiry and late writes. Tests use temporary SQLite; full
  PostgreSQL/concurrency and Docker deployment verification are still required.

The student UI was also exercised with Chromium at desktop and mobile widths
against the FastAPI/SQLite development API: login, instruction acceptance,
single- and multi-select choices, refresh/resume, review flag, submission and
solution filters. The timer remains visible while scrolling the exam.

## Staff subject and exam dashboards

Both administrators and teachers may manage the shared subject catalogue and all
exams. Only administrators can create user accounts. Students cannot access
staff endpoints or answer keys for unfinished attempts.

### Prefilled subjects

- Maths
- History (with special reference to Gujarat)
- Cultural Heritage (India & Gujarat)
- Indian Polity, Constitution, Social Justice & International Relations
- Reasoning & General Mental Ability
- Indian & Gujarat Economy and Planning
- Geography (Physical, Indian, and Gujarat)
- Science, Technology & Environment
- Current Events

The initial Alembic migration seeds missing default subjects by stable identifiers, so
renaming a default subject does not create a second copy at restart. The Subjects
dashboard allows adding, searching and editing names/descriptions; duplicate
names are rejected case-insensitively. A subject's ID remains stable when renamed.

### Exam builder

1. Open **Exams → Create exam**. Enter the title, optional description and
   duration in minutes.
2. Add one section for each chosen subject. All questions in a section belong
   to that subject. Add/remove/reorder sections and questions.
3. For each question, enter the prompt, single-select or multi-select MCQ type,
   positive marks and nonnegative wrong-answer deduction, 2–20 distinct options,
   correct option(s), and optional explanation. Scores support two decimal places.
4. Question count and maximum marks are calculated from the question structure.
   One overall timer applies to the exam. The builder supports up to 500
   questions per exam and 100 subject sections.
5. Save a draft, reopen it using **Edit** beside the exam name, then publish when ready. Students see
   published exams immediately. Empty drafts can be saved, but every section
   needs questions before publication.
6. Published exams are read-only. An unused published exam can be returned to
   draft; once a student has an attempt, duplicate the exam to create an editable
   draft instead. Duplication does not copy attempts/results.

### Schema upgrade

The new `subjects` table stores a unique stable code, subject name, normalized
unique name and optional description. `exam_sections.subject_id` is a foreign key
to the subject (questions inherit the subject through their section).
The existing section title is retained as a historical snapshot, so a subject
rename cannot rewrite results for old student attempts. Saving a draft captures
the current catalogue name.
`exams.revision` prevents stale concurrent authoring updates;
`exams.created_by_id` records the creating staff account for new exams.
The initial Alembic migration backfills previous section subjects (Maths and Reasoning
aliases are recognized; additional legacy subjects are preserved when necessary).
Existing exams, choices, attempt IDs and scores are not replaced.

Back up PostgreSQL before applying an upgrade. Alembic tracks revisions in `alembic_version`. Use a dedicated migration job and a single bootstrap process before a multi-instance production deployment.

### Staff API

| Method | Endpoint |
| --- | --- |
| GET | `/staff/subjects` |
| POST | `/staff/subjects` |
| PUT | `/staff/subjects/{subject_id}` |
| GET | `/staff/exams` |
| POST | `/staff/exams` |
| GET | `/staff/exams/{exam_id}` |
| PUT | `/staff/exams/{exam_id}` (requires current revision) |
| POST | `/staff/exams/{exam_id}/publish` (requires current revision) |
| POST | `/staff/exams/{exam_id}/return-to-draft` (requires current revision, no attempts) |
| POST | `/staff/exams/{exam_id}/duplicate` |

All staff routes reject students and unauthenticated users. Write routes verify
the frontend origin; publication and draft changes lock the same PostgreSQL
exam row as attempt start. The backend test covers all three roles, legacy
subject migration, rename persistence, question validation, draft edits,
revision conflicts, publication, attempt immutability, duplication and scoring.
The automated integration database is SQLite; PostgreSQL/Docker and concurrent
production load testing remain pending.

The teacher-to-student workflow was also exercised in Chromium at desktop and
mobile widths: add/edit a subject, create a two-section draft with single- and
multi-select questions, reopen, publish, sign in as a student, complete and
grade the newly authored exam.

## Standalone PostgreSQL schema creation

The complete fresh-install DDL is in [database/schema.sql](database/schema.sql).
It defines all nine tables, their primary/foreign/unique keys, check constraints,
indexes and the nine default subjects. It is generated from the same SQLAlchemy
metadata used by the application, so the two schema definitions stay aligned.

**Docker Compose:** Alembic is now the sole schema initializer for new volumes.
The standalone SQL script is no longer mounted into PostgreSQL, to avoid applying
the latest schema before historical migrations. The backend also adopts existing
volumes initialized by the previous release, then performs admin
bootstrap (using `ADMIN_EMAIL` and `ADMIN_PASSWORD`), and optional demo exam seeding.
No password hashes or user accounts are inserted by the SQL script; the optional Python seed creates demo accounts.

**Manual installation:** Create an empty PostgreSQL database (for example,
`loginapp`) and grant the application database user the necessary privileges.
Then, from the repository root, run:

```bash
psql -h localhost -U appuser -d loginapp -v ON_ERROR_STOP=1 -f database/schema.sql
```

Use the appropriate host, user and database for your configuration. You can
also open and execute the script in pgAdmin's Query Tool against an empty
database. The script runs in a transaction. For this release, Alembic can adopt a database
initialized with this snapshot on first startup. When adding future revisions,
review snapshot adoption and stamping before using a newer standalone script.
It is **not an upgrade script**:
do not run it against an existing examApp database. For existing Docker
volumes, leave the data volume in place; Alembic handles the supported earlier schemas. Back up before upgrading and
never delete a data volume just to apply a schema change.

**Keep schema.sql up to date:** When SQLAlchemy models change, create and review an Alembic revision first, then regenerate the
script and check the result (run from the repository root, with the backend's
requirements installed in your Python environment):

```bash
cd backend
python -m scripts.generate_schema
python -m scripts.generate_schema --check
```

This generation step is offline and does not modify a database. Application
level validation (roles, cross-question answer ownership, question correctness,
publication/attempt rules) remains enforced by the FastAPI backend rather than
being duplicated in SQL.

## Alembic database migrations

The backend runs `alembic upgrade head` automatically at startup, before creating
any users or sample exams. Alembic records the applied revision in the
`alembic_version` table. Existing installations are adopted without deleting
users, exams, or attempts. The initial revision recognizes the previous
examApp schemas; arbitrary manually modified databases are not supported.

| Revision | Purpose |
| --- | --- |
| `0001_initial_schema` | Create or adopt the existing exam schema, backfill roles/subjects and seed the default subjects |
| `0002_usernames` | Add an optional unique username to users |

### Run migrations manually with Docker

From the project root, after configuring `.env`:

```bash
docker compose build backend
docker compose run --rm backend alembic upgrade head
docker compose run --rm backend alembic current
docker compose run --rm backend alembic history
docker compose up --build
```

On an existing deployment, back up PostgreSQL and stop the backend before
upgrading. Retain the database volume. The baseline migration needs a live
database to inspect legacy schemas; offline SQL migration generation is not
supported. The baseline cannot be downgraded safely. Restore a verified backup
if a rollback across that revision is required.

### Local Python development

From the backend directory, with your Python virtual environment active,
install the requirements and set the database URL (example for the local
Compose database; substitute your own credentials):

```bash
cd backend
python -m pip install -r requirements.txt
export DATABASE_URL='postgresql+psycopg://appuser:change-this-local-password@localhost:5432/loginapp'
alembic upgrade head
alembic current
alembic history
```

On Windows PowerShell use `$env:DATABASE_URL = 'postgresql+psycopg://...'`
with your real connection URL instead of `export`. The database must already
exist. The Alembic CLI does not require a JWT secret; the running API does.

For future schema changes, modify the SQLAlchemy models first, then:

```bash
alembic revision --autogenerate -m "describe schema change"
# Review and edit the generated revision, especially data migrations.
alembic upgrade head
alembic check
python -m scripts.generate_schema
python -m scripts.generate_schema --check
```

Commit the new migration, updated models and regenerated standalone schema
together. Never edit an already-applied migration to make a new change.

## Optional sample user accounts (local testing only)

For a development database, set `SEED_DEMO_USERS=true` in `.env` and run
`docker compose up --build`. Existing accounts can continue to sign in by email.
Enter the username and password below; the server detects the role.

| Username | Password | Role |
| --- | --- | --- |
| admin | password@1234 | admin |
| teacher1 | test@1234 | teacher |
| teacher2 | test@1234 | teacher |
| ravi | test | student |
| neha | test | student |
| sunil | test | student |

Each demo user's email is `<username>@example.com`. The demo seed stores
Argon2 password hashes, not plaintext passwords, and creates only missing
accounts. If a username or email already exists, the existing account remains
unchanged (even if its password or role differs). The demo admin is seeded
before the regular bootstrap, so a fresh demo database does not require
`ADMIN_EMAIL` or `ADMIN_PASSWORD`. A valid `JWT_SECRET` is still required.

The seed is disabled by default. To explicitly seed a running local installation:

```bash
docker compose exec backend python -m app.seed_users
```

Do not enable demo users in production; these credentials are public and weak
by design. Turning the flag off prevents future automatic seeding but does not
delete existing demo accounts. Use a separate database for real users.
Only the demo seed bypasses the normal 8-character minimum password requirement;
admin-created accounts still require at least 8 characters.

## Northflank deployment (Sandbox / test environment)

Use the same GitHub branch and keep local Docker Compose unchanged. Northflank
can host two application services and one PostgreSQL addon in a project,
subject to the Sandbox limits. See [Northflank deployment guide](DEPLOY_NORTHFLANK.md)
for step-by-step setup, secret configuration, private networking, health probes,
and synthetic load testing with 10, 25, 50, and 100 students.

Cloud traffic flows through one public HTTPS Next.js URL: browser API calls go
to `/api/...`, and a server-side route handler forwards them to the private
FastAPI service using the runtime `BACKEND_URL`. This avoids cross-site cookies
and does not require a public backend or database. All authentication and role
checks remain in FastAPI. The frontend production Docker stage runs a built
standalone Next.js server; Docker Compose explicitly selects the development
stage. If running Next.js directly without Docker, it proxies to
`http://127.0.0.1:8000` by default. Set `BACKEND_URL` at runtime to override it.

The backend accepts managed `postgresql://` and `postgres://` URLs as well as
explicit `postgresql+psycopg://` URLs; Alembic uses the same normalization.
For a small test instance, the defaults are five PostgreSQL pool connections,
no overflow, a 20-second pool timeout, at most 12 admitted API requests, two simultaneous Argon2 operations, and
a two-second background expiry interval. See the deployment guide for tuning
and capacity caveats. These are starting values, not a 100-user guarantee.


### English and Gujarati question language

On the second student instruction screen, select **English** or **ગુજરાતી** (when every question and answer option has a Gujarati translation) before starting. The selected language remains fixed throughout the attempt and results, including after reconnecting. Existing attempts default to English. Staff may enter Gujarati question text, option text and an optional Gujarati explanation alongside English content in the exam editor. A partially translated exam offers only English until all question and option translations are complete. The original `practice-01` demo exam has both languages in seed data, and Alembic migration `0003_exam_languages` backfills an existing copy. Back up the database before migrations. Run `cd backend && python -m alembic upgrade head` or let normal backend startup perform the migration. No database reset is required.


### Free and paid exam types; retakes

An exam has an `exam_type_code` referencing the `exam_types` database catalogue. Built-in types are `free` (repeat attempts allowed, no access requirement) and `paid` (one attempt, purchase/access required). Staff choose the type for drafts in the exam builder; existing exams migrate to Free. Future type codes can be added to the catalogue with policies rather than changing the exam schema. Published exams with attempts cannot have their type changed; duplicate to make a new version.

After submitting or expiring a Free exam, students can select **Retake free exam** to begin a new timed attempt. A live attempt always resumes; each completed attempt remains available through **Attempt history** or `GET /student/exams/{exam_id}/attempts`. Previous results are never overwritten. Rankings currently compare all finalized attempts (not distinct students), including retakes.

**Paid exams cannot be started yet:** purchasing and entitlement verification are deliberately not implemented. They are shown as locked. Add a server-side entitlement flow before allowing paid starts; do not grant access based solely on client UI flags. No subscription, checkout or payment credentials are stored.

Alembic `0004_exam_types_and_retakes` removes the old one-attempt unique constraint, adds numbered attempts and a unique partial index for in-progress attempts, and creates the type catalogue. Take a database backup before deploying. Normal backend startup upgrades automatically, or run `cd backend && python -m alembic upgrade head` on an isolated database first.


### Unified sign-in
All account types sign in using username or email and password. The server determines the role from the authenticated account and the UI opens the appropriate dashboard. Older API clients may still supply a matching role; it never grants privileges.

### Student self-registration

On the login page, select **Create a student account**. Username (3–64 characters),
full name in English (letters, spaces, periods, apostrophes or hyphens), email, phone, password (12–128 characters), and country are required. Signup has no language selector; question language is selected only when starting an exam.
Confirm the password in the UI; a state/region is required when the country has
ISO subdivisions. India and Gujarat are preselected. The server validates all
fields, normalizes email and username, stores phones in E.164, and creates only
students. No role selection is accepted. A successful registration returns to sign-in.

`GET /auth/countries` and `GET /auth/countries/{country}/states` return code/name
lists from [pycountry](https://pypi.org/project/pycountry/24.6.1/) (Debian iso-codes,
ISO 3166-1/-2), using the same source for server-side validation. No third-party
runtime requests or API credentials are needed; update the pinned package to
refresh the catalogue. Phone validation uses the pinned phonenumbers library.
Email and phone format validation does not establish ownership. Optional email OTP verification, CAPTCHA and registration abuse controls are described below; phone ownership verification remains follow-up work.

`POST /auth/register` accepts username, name, email, phone, password, country
(two-letter ISO code), and state (ISO subdivision code or null if unavailable).
Duplicate normalized usernames or emails return 409. Successful creation returns
201 with the standard user response (no password/profile PII or session cookie).
Alembic revision `0005_student_signup` adds nullable profile columns for existing
users; new public registrations enforce required fields in the API. Existing
accounts can still sign in without filling the new fields. Take a verified
database backup before hosted migration.


### Dashboard navigation and configurable lists

Admins have independent **Users**, **Settings** and **Payments** tabs. Users contains account management only. Settings groups authentication flags (`enable_otp`, `enable_captcha`) and payment configuration (`is_payment_enabled`, provider). Payments contains order recovery and financial operations. Teachers retain the shared Subjects, Exams, Exam categories, Exam sets and Catalogue dashboards, not admin settings or payment management.

Every management table (including Catalogue, Payments, Audit, workbook preview and student payment history) keeps all columns visible. Drag the divider at the right edge of a column header to change its width; double-click to restore that column’s default. Keyboard users can focus a divider, use Left/Right (Shift for larger steps), or press Home to reset. Widths are saved independently per table in the current browser, not the database. Wide lists scroll within their card. Run regression tests with Node 22.18+ using `cd frontend && node --test tests/*.test.mjs`.

### Optional authentication security (test environment)

From **Settings → Authentication security**, an admin may independently set
`enable_otp` and `enable_captcha` after confirming their password.
Both are initially false; update through the admin UI, never from a public client.
Enabling a flag requires corresponding provider credentials in the backend environment.
Disable protections only for controlled testing; current feature flags are read
server-side for each protected operation. A user with an old page may need to refresh
if settings change while the form is open.

- OTP: Brevo transactional HTTPS API; configure `BREVO_API_KEY` and
  `BREVO_SENDER_EMAIL` (verified sender). No domain purchase is needed for local
  tests; successful real delivery without an owned domain depends on Brevo's sender
  approval and recipient deliverability. Railway's trial SMTP restriction is avoided.
- CAPTCHA: configure `TURNSTILE_SITE_KEY` and `TURNSTILE_SECRET_KEY`.
  Register the actual Railway frontend hostname in Cloudflare Turnstile. The site
  key is public; the secret and Brevo key are backend-only. The server validates
  action and hostname; each token is reserved once locally.
- With both false, all signup and login flows work without external services.
  Password recovery is disabled when OTP is off, never bypassed.
- OTP on: signups require a valid six-digit code for that email (5 minutes, 5
  guesses, 60 seconds between sends). Existing accounts are not retroactively
  marked verified; self-service recovery is for email-verified students only.
  Staff/legacy accounts must contact an administrator. Successful reset invalidates
  earlier sessions. Email OTP is verification/recovery, not strong MFA.
- CAPTCHA on: sign-in, signup, OTP send/resend, and password reset require fresh
  action-specific tokens. Authenticated exam flows never require CAPTCHA.
- Rate limits are independent of flags: five sign-in attempts per account per
  fixed five-minute window (cleared on successful login), 200 login requests per
  IP per five minutes, signup/recovery counters, five OTP requests per email per
  hour, 30 per IP per hour and a global limit of 250 sends per day. Railway must
  keep the backend private, and the Next.js proxy forwards only its ingress
  X-Real-IP for the hosted IP limit. Configure stricter limits before production.
- Logs include event types and internal user IDs, not passwords, OTPs, raw
  emails, tokens or provider secrets. Authentication is still not production-hardened:
  review account-enumeration timing, provider failures, abuse/monitoring, backup
  and concurrent PostgreSQL behavior before external exposure.

Use an isolated local database for tests. Provider calls are mocked in automated
tests, not bypassed via a publicly accessible fixed OTP. There is no debug OTP
endpoint. Before enabling both switches on Railway, configure provider variables
and complete a real email delivery/CAPTCHA smoke test while retaining admin access.
Migration `0006_auth_security` is additive; back up the database before deploying.

### Exam set workflow

Admins and teachers manage categories in **Exam categories**; select Create category or Edit, then save the name and optional description. Admins alone can archive or restore visibility. Admins and teachers can create exams with an active category and a free/paid access type, optionally selecting a compatible draft exam set. In **Exam sets**, create a named set (e.g. GPSC Set 1), select its category and free/paid access, and add or reorder up to 100 existing or draft exams. Free sets accept only free exams; paid sets can include free previews. Publish all member exams before publishing the set. Published set membership, category and access are locked to preserve student access. Students browse by category/access, enroll in free sets and track progress. Paid access stays locked until entitlement/payment is implemented. No sample sets are required.

### Gujarat previous papers
In Admin → Exam categories, select **Archive** in the category row and confirm, or select **Restore** to show it again. Use the **Archived** filter to locate archived categories. The direct action changes visibility only and preserves names, descriptions and relationships. The edit form also retains its visibility control. In Admin or Teacher → Catalogue → Previous papers, add a title, year, category, source name and HTTPS URL, and choose publication status. Public/student Browse → Previous papers displays linked sources by category; PDFs are not hosted by examApp. The initial migration includes two source references per Gujarat exam group.

### Exam set catalogue cards

In Admin or Teacher → **Exam sets**, enter a description, optional JPG/PNG/WebP cover up to 2 MiB, comma-separated tags and one highlight per line. Paid sets can have an original price and an optional lower sale price in INR; a live preview shows the discount and actual question/test counts. Free sets show Free; unpriced paid sets show pricing coming soon. Published sets permit promotion-only updates while member exams, access and category remain locked. Covers are normalized and stored in PostgreSQL for the test environment; no external image/storage service or payment integration is required. Migration 0009_course_presentation adds two tables without altering existing data; back up before upgrading.

### Recover access by provisioning a second administrator

If an existing administrator password was changed only in Railway's `ADMIN_PASSWORD` variable, the stored password is **not** changed. The original bootstrap runs only when there is no admin account.

To create one additional administrator without resetting any users or their data, configure these **private Railway variables on the exam-backend service**, using a distinct real email address not already in use:

- `SECONDARY_ADMIN_EMAIL`: the new administrator's email address.
- `SECONDARY_ADMIN_USERNAME` (optional): an unused username, e.g. `adminbackup`.
- `SECONDARY_ADMIN_PASSWORD`: a strong, unique password of at least 12 characters.

Deploy/restart the backend after setting both required variables. Its startup migration creates the new admin only if that email does not exist; subsequent restarts leave it unchanged. If the email belongs to a student/teacher, startup refuses rather than promoting it. Sign in using the new email or username and that password.

**Immediately remove the three `SECONDARY_ADMIN_*` variables from Railway after verifying access**, then restart normally. The account persists in PostgreSQL; deleting these variables does not delete the administrator. Never commit the actual credentials, use example or shared passwords, or rely on this mechanism to reset an existing admin. The old admin is preserved for an authenticated reset or later review.


### Edit, delete and recover admin accounts

Sign in as an administrator and open **Users**. Accounts are ordered Admin, Teacher, Student. **Edit** can change email, username, role or set a replacement password (minimum 12 characters), for instance resetting the original admin account using a working backup admin login. Leave New password blank to keep it unchanged. The edited account's existing sessions are invalidated, and the new credentials work immediately. **Delete** permanently removes only accounts without linked authored exams, student attempts or course enrollments; accounts with linked records cannot be deleted. An administrator cannot delete or demote their own account. Delete has a separate confirmation step.


### Admin Users screen layout

The **Create User** button opens a compact two-column account form in a dialog (single column on narrow screens). All user table fields remain available; resize widths using the header dividers.


### List-first authoring views

Admin/teacher catalogues open into their respective **lists**. Select **Create Category**, **Add Subject**, **Create Exam Set**, or **Add Previous Paper** to open a dedicated editor view; select Edit next to an existing item to work with the same form. Cancel/Back returns to the list without saving. After a successful Save, the list refreshes. Nothing in the initial list view creates an item until explicitly submitted.


## Payment gateway setup (initial test-mode rollout)

**New checkout is OFF by default.** Admin → **Settings → Payment settings** contains an `is_payment_enabled` switch and a provider dropdown. You can switch between the two implemented adapters, **Razorpay** and **Cashfree**, without editing code. The server does not store payment keys in the database. Any new, unsupported provider still needs an adapter implementing the common order/verification/webhook contract.

1. On the Railway **exam-backend** service, configure **one provider's** test credentials as environment variables:
   - **Razorpay:** `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET`. Enable automatic payment capture for that account.
   - **Cashfree:** `CASHFREE_CLIENT_ID`, `CASHFREE_CLIENT_SECRET`, `CASHFREE_ENV=sandbox` (change to `production` only after testing and merchant onboarding). Cashfree checkout requires a valid student contact phone.
2. Register a webhook URL on the provider dashboard, replacing the hostname if necessary:
   - Razorpay: `https://exam-frontend-production-612c1095.up.railway.app/api/payments/webhooks/razorpay` and events **payment.captured** and **order.paid**.
   - Cashfree: `https://exam-frontend-production-612c1095.up.railway.app/api/payments/webhooks/cashfree` and the **PAYMENT_SUCCESS_WEBHOOK** event.
   Use the gateway's appropriate test or production environment and do not expose webhook signing secrets.
3. In Admin → Settings → Payment settings, select the provider and enable `is_payment_enabled`. If required keys are absent, the backend refuses to enable checkout.
4. Create a published, **paid** exam set with at least one exam and an original price of at least ₹1; optional discount price is used at checkout. In a separate student account, click **Pay securely & unlock**. Test successful, failed, closed, delayed and duplicated callback flows; verify that only provider-confirmed paid orders grant course enrollment, and paid exams unlock.
5. Keep checkout disabled until merchant KYC/onboarding, bank settlement, authorized domain, refunds/cancellations, chargebacks, GST/invoice policies, monitoring and a tested backup/reconciliation procedure are ready.

### Security and operations

- Payment amounts are calculated on the backend in INR **paise**; the browser cannot choose price or provider credentials. The order stores a pricing snapshot, linked student/course and selected provider.
- A browser callback is **not** proof of payment. Razorpay checkout signatures are validated with HMAC and actual captured payment amount/currency/order is fetched from Razorpay. Cashfree payment status and amount are fetched from Cashfree. Webhook HMACs are checked against the raw body, then the provider API is queried before fulfillment.
- Purchase records are retained if the payment flag is disabled. Never set secrets in GitHub or share them in chat.
- If provider verification is delayed after checkout, the student can use **Check payment status**. Do not pay twice for an unsettled order. For any charge that appears in the provider dashboard but not in examApp, reconcile before attempting another payment.
- Live money movement has **not** been verified by the automated mock-provider tests. Perform sandbox and limited live end-to-end tests before production use.


### Phase 1 — Payment reliability (implemented, not yet merchant-certified)

The checkout reliability layer now includes:
- **Checkout idempotency:** the student web client reuses a session-scoped `Idempotency-Key`. PostgreSQL enforces uniqueness per student, and repeated successful requests return the same provider checkout order rather than posting a second charge.
- **Safe provider creation:** Cashfree uses the same durable merchant order ID and `x-idempotency-key`; Razorpay uses the durable merchant receipt. A lost create response leaves the transaction unresolved for provider lookup; no blind create retry.
- **State machine:** `initiated → pending → paid` with `review`, `failed` and `expired` as controlled states. Invalid transitions raise errors. State transitions are recorded in `payment_transitions`.
- **Signed webhook inbox:** validate signatures first, then insert one unique event in `payment_webhook_events` before HTTP 200. Razorpay uses `x-razorpay-event-id`; Cashfree uses the digest of the authenticated raw payload. Duplicate deliveries are harmless; out-of-order notifications cannot downgrade a paid order.
- **Automatic reconciliation:** a FastAPI background worker checks both due webhooks and old pending/uncertain orders every 30 seconds by default. PostgreSQL `FOR UPDATE SKIP LOCKED` prevents concurrent workers claiming the same record. Errors are rescheduled with bounded exponential backoff and jitter.
- **Confirmed fulfillment:** the provider is queried for captured/paid status, matching order, currency and snapshotted amount. Only then do one DB transaction create the enrollment and mark the payment paid.
- **Hanging payments:** unresolved creation is looked up with the original merchant order/receipt. Verified Cashfree terminal expiry can close the order. Unknown states instead become `review` and block new charges until a provider lookup or operator investigation resolves them. Never treat age alone as proof of failure.
- **Admin recovery:** Admin → Payments → Payment recovery lists recent orders and supports **Recheck provider** for unsettled transactions. This only reads the provider; it cannot force mark a payment paid or create another charge.
- **Tests:** mocked provider/order APIs, HMAC webhook signatures, duplicate callbacks, checkout key reuse, uncertain creation recovery, entitlement uniqueness and migration checks.

**Safety:** `is_payment_enabled` remains OFF by default. Merchant sandbox integration and operational checks are mandatory before enabling real payment collection. Review orders may require manual provider-dashboard investigation; the system intentionally does not automatically mark an ambiguous Razorpay payment as failed or permit a second charge. Refunds/disputes, financial ledger, live settlement matching and commercial compliance are separate later phases.

`PAYMENT_RECONCILIATION_SECONDS` optionally sets the worker interval (10–600 seconds, default 30). Multiple app instances are supported through database claims; schedule only one service with adequate database connection capacity.


### Phase 2 — Financial operations and customer support

Phase 2 introduces an operator-facing **Financial operations** section under Admin → Payments.

- **Accounting:** each provider-verified captured payment posts an equal INR-paise debit to `gateway_clearing` and credit to `exam_sales`. Each provider-confirmed refund posts an equal debit to `sales_refunds` and credit to `gateway_clearing`. A unique journal source prevents repeated postings after retried callbacks. The journal, payment state, enrollment, audit record and outbox entry participate in the same database transaction.
- **Refund registration:** initiate the refund yourself in the merchant provider dashboard. Enter the resulting provider-issued refund reference, amount and reason under Admin → Financial operations → Refunds; the app checks Razorpay or Cashfree's API before marking the refund `succeeded`. **The app does not initiate refunds or reverse customer access automatically.** Partial refunds are allowed up to the verified captured amount, and duplicate references are rejected or returned idempotently.
- **Disputes:** record a provider-dashboard dispute, amount and evidence note. Such records remain `reported_unverified` and do not automatically change financial postings or student access. Independently verify chargeback decisions with the provider.
- **Settlements:** record provider/bank report entries with gross, fee, tax, net and settlement references. The application validates arithmetic and optional order identity, and deliberately labels every operator-imported entry `unverified`. This is **not** automated bank reconciliation and must not be interpreted as proof that a deposit occurred.
- **Support:** students with an unresolved payment can submit **Report a payment issue** without creating another charge. Admin can list cases and mark them investigating or resolved. The original payment remains linked to the case.
- **Alerts:** a periodic worker raises deduplicated persistent alerts for unresolved purchases and repeated webhook-processing problems, and the system raises new-case/dispute alerts. Admin can acknowledge them. These are **in-app alerts**, not real-time push/email notifications.
- **Audit and transactional outbox:** payment capture, refund registration/verification, settlement evidence, dispute reports, support and alert actions generate database audit records. Payment capture/refund emits durable `payment_outbox` events in the same transaction; the event queue currently has an Admin inspection view, **not an external delivery subscriber**.
- **Restrictions:** all finance endpoints enforce Admin identity, origin checks for mutations and server-side ownership checks. Provider credentials remain backend environment variables. Account deletion remains blocked where related payment records exist.

New tables are installed with additive Alembic revision `0012_finance_controls`. No merchant keys, transactions, or prior payment data are overwritten.

**Still needed before real-money activation:** successful provider sandbox integration and failure/restart tests; verified bank reconciliation ingestion, real settlement fee/chargeback posting policies, refund dispute workflow signoff, external alert delivery/monitoring and commercial/accounting compliance. Keep `is_payment_enabled=false` until those are verified.


### Student purchase and support history

Students can open **My payments** on the Student dashboard to see their own payment attempts and recorded refund statuses and open payment support cases for completed or pending orders. The list is scoped to their login; admin and other students cannot fetch another student's payment history. Refund amounts and statuses reflect provider-confirmed records, not a promise of settlement timing. Admin → Financial operations → Ledger provides read-only balanced debit/credit postings (up to the latest 100 journals).

### Delete staff-managed content

Administrators and teachers see Subjects, Exams, Exam categories, Exam sets and Catalogue. Choose **Delete** on the relevant list row and confirm. The server refuses to delete subjects/categories still in use, exams with attempts or set memberships, built-in samples, and sets with enrollment or payment history. Deleting an otherwise eligible set preserves its individual exams. In Catalogue → Exam assignments, **Remove assignment** unlinks the selected category, not the exam; set memberships may prevent unlinking. Previous-paper deletion removes only the catalogue reference. Students retain Browse and their own exam/course views; they cannot call staff endpoints. No migration is required.


### Session inactivity, exam-set drafts and audit trail

Admin, Teacher and Student logins end after five minutes of inactivity. Typing, clicking, scrolling or moving the pointer in a visible app tab renews activity; background exam timers/API reads do not. The backend rejects expired or revoked cookies even if a browser is asleep. The existing 12-hour absolute expiry remains in effect. Sign in again to resume a saved exam attempt if its deadline has not elapsed. Unsaved staff form changes are not retained after sign-out.

Under **Exam sets**, choose **Save draft** without publishing (an empty draft is allowed), then reopen via **Edit**. **Publish set** is a separate action and requires at least one published exam and no unpublished members. Only published sets appear on the public/student main page. Existing edit/delete guards preserve student attempts, enrollment and payment history.

Under **Audit** (admin only), filter by action, record type or search text; resize columns and browse the newest-first pages. The audit records successful human management activity after release, including account/content changes, publishing, settings and manual finance operations, but does not store passwords, tokens, uploaded bytes, question text or answers. Existing financial events retain their dedicated audit history. No edit/delete audit endpoints are exposed.

Migration `0013_sessions_audit` creates two new tables; back up the database before hosted migration. Existing logins must reauthenticate once because older JWTs have no durable session identifier. The migration does not delete or change existing user/exam/financial data.

### Excel import and export in the exam editor

Sign in as Admin or Teacher, then **Exams → Create exam → Import questions from Excel**. Click **Download sample format (.xlsx)**. Replace the two illustrative rows with your own. Keep the exact two worksheet names and header names; subjects must already exist in Subjects.

| English column | How to fill it |
| --- | --- |
| # | Unique positive whole-number ID (up to 9 digits) |
| Subject | Existing subject name |
| Question | English question |
| Option A, Option B, Option C, Option D | A and B required; C/D optional, no gaps |
| Correct Answers | A single letter, e.g. B, or comma-separated letters, e.g. A,C |
| Question Type | Optional single or multiple; otherwise inferred |
| Positive Marks, Negative Marks | Optional; blank uses editor defaults (initially 1 / 0.25) |
| Explanation | Optional solution |

Gujarati needs the same IDs, Question, corresponding Option A–D, and optional Explanation. The worksheet can be header-only for English-only import. When using Gujarati, enter matching IDs for every question; an ID-only row is allowed for an untranslated question, but partial translation is rejected. Option columns E–T can be added consecutively to both sheets for longer existing MCQs. ID joins do not depend on sheet order. Use plain text/numbers rather than formulas or dates.

Choose the default marks and your workbook, then **Validate & preview**. Review both languages, options/answers, types and marks; fix any sheet/row/column errors in Excel and re-upload. No existing questions change if validation fails or you cancel the preview. **Add questions to draft** appends to existing matching subject sections and creates missing sections for existing subjects; questions remain editable. Uploaded content is not persisted until **Save draft** or **Publish exam**. The final combined draft cannot exceed 500 questions or 100 sections. Saved exams have **Download saved questions (.xlsx)**; this includes sensitive staff-only answer keys, so keep exports private. The download is the last saved version, not unsaved edits. Excel imports require no database migration. The audit create/edit entry includes an editor-reported Excel workflow indicator, but not uploaded file data or answer keys.

Limits: .xlsx only, 5 MiB upload, 32 MiB unpacked, 500 question rows per sheet. No macros, embedded objects, formulas or external workbook links. Run the isolated workbook integration test with `cd backend && python -m unittest discover -s tests -p 'test_exam_workbooks.py' -v`.

### Compact staff authoring

Create and edit forms use compact responsive fields. The exam editor separates Details, Questions and Import / export Excel; the sample workbook is available in the Excel section. Exam sets separate Details & exams from Promotion & pricing. Select a category, search the available exam list by title or ID, check multiple exams, and reorder or remove selections in the included list. Paid exams are shown but disabled for free sets. Selection persists across searches; changing category/access confirms removal of incompatible selections. Existing publication and membership rules still apply.
