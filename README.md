# examApp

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
| Public registration | No | No | No |

The student dashboard includes timed exams and results. Teacher exam-authoring, course and subscription functions are not implemented yet.

## Start on your computer

1. Install Docker Desktop and extract the project.
2. Open the project directory in a terminal. Copy `.env.example` to `.env` (Windows PowerShell: `Copy-Item .env.example .env`; macOS/Linux: `cp .env.example .env`).
3. Set `ADMIN_EMAIL` and your own `ADMIN_PASSWORD` (8–128 characters) in `.env`. Set `JWT_SECRET` to a long, random string (at least 32 characters). For example, generate one with Python: `python -c "import secrets; print(secrets.token_hex(32))"`. Keep these secrets private.
4. Run `docker compose up --build`.
5. Open http://localhost:3000; choose **Admin** and sign in with the administrator credentials you configured.
6. Create teacher, student or additional admin accounts under **User management**. New accounts can sign in by choosing their corresponding role.

The first admin is created automatically only if no admin exists. Changing the bootstrap password later does not reset an existing admin's password. You can clear the bootstrap password from the environment after the initial account exists. The initial password for each created account is set by the admin; no email, forced rotation or reset functionality is included yet.

API documentation: http://localhost:8000/docs.

## Existing database

If you ran version 1, keep using its original Compose project name and database volume to retain existing users. When starting version 2, the backend adds a role column if missing, assigning existing users the student role. Choose a bootstrap admin email not belonging to an existing account. Back up the database before upgrading. Do not use `docker compose down -v` unless you want to delete all account data.

## API

- `POST /auth/login` — email, password and role
- `GET /auth/me` — authenticated user's actual database role
- `POST /auth/logout` — removes session cookie
- `GET /admin/users` — admin-only account list
- `POST /admin/users` — admin-only account creation, with email, password and role
- `GET /health` — health endpoint

Unauthorized requests receive HTTP 401, authenticated non-admin users receive HTTP 403 on admin endpoints. The selected login role is verified against the database; selecting Admin cannot elevate privileges. Passwords are hashed with Argon2. The signed session cookie is HTTP-only.

## Before production

This is a local development starter, not a complete production identity system. The Compose services bind to localhost; the PostgreSQL password is unchanged from version 1 for local volume compatibility. Rotate secrets, use HTTPS with secure cookies, use a maintained dependency lockfile and audit/update dependencies, add rate limits, session revocation, robust CSRF protection for your deployment, password reset/rotation, email verification, audit logging, pagination, account lifecycle management and database migrations. The current migration/bootstrap is designed for a single backend instance, not parallel startup. Logout clears the browser cookie; it does not revoke a copied token.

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

Local Docker Compose seeds an original seven-question, ten-minute practice exam
in three sections (including multi-select and Gujarati content). Set
`SEED_DEMO_EXAM=false` before first launch to prevent sample data creation.
Existing demo data is not deleted by this switch. Real question banks and
answer keys must not be committed to a public repository.

### Database schema

The existing `users` table is preserved. SQLAlchemy creates these additional tables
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
- Authoring, publishing workflows, subscriptions/assignments, retakes, question
  media, partial credit, per-question time tracking and exam proctoring are
  future features. Treat published exam content as immutable; do not manually
  change questions/options/marks while attempts exist. Add exam versioning and
  proper migrations before implementing authoring.
- Run the existing automated check with `python -m unittest discover -s tests -v`
  from backend. It covers role restrictions, attempt ownership, one-attempt
  rule, saved/review state, option validation, single/multiple scoring, result
  access, deadline expiry and late writes. Tests use temporary SQLite; full
  PostgreSQL/concurrency and Docker deployment verification are still required.

The student UI was also exercised with Chromium at desktop and mobile widths
against the FastAPI/SQLite development API: login, instruction acceptance,
single- and multi-select choices, refresh/resume, review flag, submission and
solution filters. The timer remains visible while scrolling the exam.
