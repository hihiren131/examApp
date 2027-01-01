# examApp — Technical architecture

Baseline: 24 December 2026. Deployed application code baseline: commit 2a67d6a. See [README.md](README.md) for local setup and detailed API contracts.

## Stack and topology

- Frontend: Next.js App Router, React, TypeScript, Node.js 22 Docker build. Production standalone server on port 3000; development stage for Docker Compose.
- Backend: Python 3.12, FastAPI, Uvicorn, Pydantic, SQLAlchemy, psycopg 3, Alembic, Argon2 and JWT-based signed session cookies. Port 8000.
- Database: PostgreSQL. Hosted on Railway in a persistent private service; local Compose has its own database volume.

```mermaid
flowchart LR
    B[Browser] -->|Public HTTPS| F[Next.js frontend]
    F -->|Private HTTP / server-side API proxy| A[FastAPI backend]
    A -->|Private PostgreSQL connection| D[(PostgreSQL)]
    A --> W[Deadline worker]
    W --> D
```

The browser calls same-origin /api paths, not a public FastAPI address. The Next.js route handler forwards allowed routes, cookies and origin, does not follow upstream redirects, and keeps backend host/credentials server-side. Backend checks origin on mutations and database role for authorization. Secure-mode session cookie is Secure, HttpOnly and SameSite=Lax. Logout clears the cookie; copied tokens are not revoked.

## Repository layout

| Location | Responsibility |
|---|---|
| frontend/app/page.tsx | Login, role routing, admin account dashboard |
| frontend/app/components/StudentExams.tsx | Student exam listing, instructions, attempt, results |
| frontend/app/components/StaffDashboard.tsx | Subject and exam authoring |
| frontend/app/api/[...path]/route.ts | Same-origin gateway |
| frontend/Dockerfile | Development and production build |
| backend/app/ | API, authentication, exam and staff business logic, database, seeds |
| backend/migrations/ and backend/alembic.ini | Versioned migration scripts/configuration |
| backend/tests/ | API, migration, authorization and exam tests |
| backend/Dockerfile | Runtime container |
| database/schema.sql | Fresh-install PostgreSQL DDL snapshot (not upgrade script) |
| scripts/load_test.py | Synthetic hosted/local exam workflow |
| docker-compose.yml / .env.example | Local development |
| DEPLOY_NORTHFLANK.md | Alternative hosting guide (not active deployment) |

## Database model

| Table | Relationships / purpose |
|---|---|
| users | Unique email, optional unique username; password hash and role; nullable name, E.164 phone, ISO country and subdivision codes (required for signup where applicable); email_verified_at and session_version |
| subjects | Stable unique code and normalized unique name; description |
| exam_types | Extensible type codes and policy flags for retakes and access requirements |
| exams | Unique exam code, exam type FK, duration, publication state, revision, creator |
| exam_sections | Exam FK and subject FK, ordered section and historical title |
| exam_questions | Section FK, order, prompt, question type, positive/negative decimal marks, solution, nullable Gujarati prompt and solution |
| exam_question_options | Question FK, ordered label, nullable Gujarati label and correctness flag |
| exam_attempts | Student/exam unique pair; server start/deadline/submission, status, immutable language (en/gu), score, current question |
| exam_responses | Unique attempt/question; visited/review flags, outcome, marks |
| exam_response_selections | Response and selected option FK composite key |
| security_settings | Singleton admin-managed enable_otp and enable_captcha booleans |
| email_challenges | Purpose-bound keyed OTP digest, expiry and attempt count |
| auth_rate_buckets | Keyed persistent fixed-window request counters and CAPTCHA replay reservations |
| alembic_version | Applied migration revision |

```mermaid
erDiagram
    USERS ||--o{ EXAM_ATTEMPTS : takes
    USERS ||--o{ EXAMS : creates
    SUBJECTS ||--o{ EXAM_SECTIONS : categorizes
    EXAMS ||--o{ EXAM_SECTIONS : includes
    EXAM_SECTIONS ||--o{ EXAM_QUESTIONS : contains
    EXAM_QUESTIONS ||--o{ EXAM_QUESTION_OPTIONS : offers
    EXAMS ||--o{ EXAM_ATTEMPTS : attempted
    EXAM_ATTEMPTS ||--o{ EXAM_RESPONSES : saves
    EXAM_QUESTIONS ||--o{ EXAM_RESPONSES : answered
    EXAM_RESPONSES ||--o{ EXAM_RESPONSE_SELECTIONS : selects
    EXAM_QUESTION_OPTIONS ||--o{ EXAM_RESPONSE_SELECTIONS : chosen
```

Current migrations: 0001_initial_schema (create/adopt prior schema, roles/subjects/default catalogue); 0002_usernames (optional unique username); 0003_exam_languages (translation fields, saved language and backfill for the seeded practice exam); 0004_exam_types_and_retakes (exam type policies, numbered attempt history and an active-attempt uniqueness index). 0005_student_signup adds nullable profile columns without changing existing data. 0006_auth_security adds verification timestamp, session version, security flags and durable challenge/rate-limit tables. Backend upgrades before bootstrap. Standalone SQL is a snapshot, not a migration. Apply new revisions with reviewed data backfills and regenerate the snapshot; back up existing data and never remove volumes to upgrade.

## API and concurrency

- /auth/login, /auth/me, /auth/logout: authentication and per-login session. GET /auth/session reads the remaining server-side idle window; POST /auth/activity advances it only while valid. Signed cookies contain a random session ID, and the login_sessions record enforces a five-minute idle window and 12-hour absolute lifetime. Existing tokens lacking a session ID must reauthenticate.
- /auth/register: public student-only registration with origin validation and Argon2 password hashing; never accepts a role. /auth/countries and /auth/countries/{country}/states serve pinned pycountry ISO 3166-1/-2 catalogue data (Debian iso-codes); top-level regions only. Phone validation uses phonenumbers. No external service calls are needed for locations. The existing user response omits new profile PII.
- /auth/security-settings: public flags and public Turnstile site key only. /admin/security-settings: admin-only GET/PUT, current password and origin validation; flags default off, enabling requires configured provider credentials.
- /auth/signup-code and /auth/reset-code: purpose-specific email OTP delivery via Brevo HTTPS with independent CAPTCHA validation if enabled. /auth/reset-password: verified-student-only, OTP required, increments session version to invalidate previous session cookies.
- /admin/users: admin-only list/create.
- /staff/subjects, /staff/exam-types and /staff/exams: staff-only subject/type catalogue, draft, revision, publish, return to draft, duplicate.
- /student/exams and /student/attempts: student-only listing, start/resume, past attempt history, response and submission, results scoped to owner. Paid exams are locked until entitlement is implemented.
- /health and /ready: liveness and database readiness; frontend /healthz.

Exam start and staff publication transitions lock the same exam row; attempt writes and finalization serialize on attempt locks. The backend stores deadlines in UTC, and checks them synchronously before accepting updates, with a periodic worker to catch up on expired attempts. API admission control, bounded database pool and bounded Argon2 work reduce overload. The served exam state must not include correctness flags until finalization.

## Active deployment — Railway (test)

Project: peaceful-adventure, production environment. Both app services deploy GitHub hihiren131/examApp from feature/role-based-login on pushes. No app service deploys from main.

| Service | Root | Dockerfile (relative to root) | Port/access | Health |
|---|---|---|---|---|
| exam-frontend | /frontend | Dockerfile | 3000 public | /healthz |
| exam-backend | /backend | Dockerfile | 8000 private | /ready |
| Postgres | Railway PostgreSQL image | managed template | 5432 private | Railway service status |

Public URL: https://exam-frontend-production-612c1095.up.railway.app

Railway runtime environment variable names (not real secrets):
- Frontend: PORT=3000; BACKEND_URL points to the private backend host and port 8000.
- Backend: PORT=8000; DATABASE_URL references Postgres.DATABASE_URL; JWT_SECRET, ADMIN_EMAIL, ADMIN_USERNAME, ADMIN_PASSWORD, FRONTEND_ORIGIN (exact public HTTPS origin), COOKIE_SECURE=true, SEED_DEMO_USERS=false, SEED_DEMO_EXAM=true.
- Current test tuning: DB_POOL_SIZE=3, DB_MAX_OVERFLOW=0, DB_POOL_TIMEOUT=20, API_MAX_IN_FLIGHT=8, AUTH_HASH_CONCURRENCY=1, EXAM_EXPIRY_POLL_SECONDS=2.

Admin bootstrap occurs only when no administrator exists. Retrieve the unique password in Railway backend Variables; do not store it in Git. Changing bootstrap password does not reset an existing user. PostgreSQL volume preserves records across redeployments. The Railway trial allowance is limited; check usage before testing and don't upgrade plans without approval.

On initial deployment all three services reached SUCCESS; public /api/ready returned HTTP 200 and a browser check confirmed all three login choices. Authenticated hosted exam workflow, hosting load/capacity, backup restore and production hardening are pending. See [ROADMAP.md](ROADMAP.md).

## Catalogue and student preparation layer

Migration 0007_catalogue adds exam_categories, exam_category_links, courses, course_exams and enrollments, with foreign keys and unique enrollment/assignment relationships. Seed categories are reference data only; no fake course content is deployed. The public GET /catalogue returns published metadata, categories and ordered course exam IDs. Admin GET /admin/catalogue includes draft metadata; POST/PUT /admin/catalogue/categories, PUT /admin/catalogue/exams/{id}, and POST/PUT /admin/catalogue/courses are administrator-only and origin-checked. Course revisions prevent lost draft edits; row locking serializes course publication with exam edits. GET /student/catalogue returns student-only enrolled/completed/in-progress IDs; POST /student/catalogue/courses/{id}/enroll grants free enrollment only. The original student exam API remains authoritative for paid access, answers, scoring and deadlines. Frontend public, student and catalogue-admin views use the same-origin gateway and a distinct teal/ink design; active examination UI remains intact.

### Previous-paper catalogue (0008)
Migration 0008 adds `exam_categories.active` and `previous_papers` (category FK, title, year, HTTPS URL, source label, publication status; category/title/year unique). Existing IDs and relationships are preserved. Public and student catalogue snapshots include published paper references only for active categories; admin snapshots include hidden entries. Admin POST/PUT `/admin/catalogue/papers[/{id}]` validates role, origin, category, year and HTTPS URL. Browser links open the source in a new tab; the backend does not fetch or mirror external files.

### Expanded sample content
The idempotent sample seeder adds practice-02 using existing exam tables; no migration/schema changes. It reuses or adds Gujarati/English subjects, preserves practice-01 intact, and copies its category association if present. The startup transaction uses a PostgreSQL advisory lock; the sample opt-in flag controls fresh installation creation.

The sample content versions are distinguished by their stable codes. When practice-02 exists, APIs expose it as Sample test; practice-01 is retired for new starts and shown in My exams only when the student has prior attempts. Existing course references and original questions/results are retained; new courses cannot reference the retired sample. No schema changes.

### Shared exam set authoring

Exam sets reuse the existing courses, course_exams, enrollments and exam_category_links tables; no schema migration. GET /staff/exam-setup provides categories and draft sets. The staff exam create API requires an active category and optionally a compatible draft set; the category link and ordered membership are committed with the exam. GET/POST /staff/exam-sets and PUT /staff/exam-sets/{id} allow both staff roles to manage set metadata and draft memberships using existing revision and origin checks. Category and access compatibility are enforced on exam and set edits; legacy admin catalogue routes remain supported. Publication requires all member exams to be published, and published membership remains immutable.

### Shared exam category dashboard

GET/POST /staff/exam-categories and PUT /staff/exam-categories/{id} expose shared category management to administrators and teachers, with origin checks on writes, database uniqueness and row locks on edits. Teachers may create active categories and edit names/descriptions without changing visibility; only administrators may archive/restore. Legacy admin category routes remain administrator-only. Existing exam, set and paper foreign keys remain unchanged; no schema migration. The dedicated staff tab uses the same-origin gateway.

### Exam set promotional metadata

Migration 0009_course_presentation adds course_presentations and course_covers (one-to-one course FK). Existing course rows are unchanged. Optional promotions include exact integer paise prices, JSON arrays of tags/highlights, and a separately served normalized WebP cover (Pillow validation, 2 MiB input, 16 MP, 1280×720 maximum bounding box, ≤400 KiB stored, original image metadata removed). Course listings retrieve only cover URLs, not bytes. Staff GET /staff/exam-sets/{id}/cover is protected; public GET /catalogue/exam-sets/{id}/cover requires published set/active category. Existing POST/PUT staff set routes save promotion atomically; PUT /staff/exam-sets/{id}/presentation is role/origin/revision checked and cannot modify membership or access. Payment entitlement is unchanged. The same-origin gateway limits set-write request bodies to 3 MiB.


### Administrator account maintenance

`GET /admin/users` sorts by role (admin, teacher, student), then email. `PUT /admin/users/{id}` modifies email, username, role and optionally sets a new Argon2 password; it bumps `session_version` to invalidate sessions after material changes. `DELETE /admin/users/{id}` is available to authenticated admins only and refuses self-deletion or deleting users with authored exams, attempts or enrollments, without cascading data loss. Both mutations require origin verification and return HTTP 409 for forbidden business-state transitions.


## Provider-neutral payment integration

`backend/app/payments.py` owns the registry of payment adapters (`Razorpay` and `Cashfree`) and two independent tables: `payment_settings` (singleton with `is_payment_enabled=false` and selected `provider`) and `payment_orders` (merchant order, provider order/payment references, student, purchased course, snapshotted INR paise, pending/paid status). The `0010_payments` Alembic revision is additive.

`GET/PUT /admin/payments/settings` is admin-only for updating the flag/provider. `GET /payments/settings` exposes only effective checkout availability and selected provider, never secrets. Students create an order at `POST /student/payments/courses/{id}/checkout`, verify it at `POST /student/payments/{order_id}/confirm`, and query status at `GET /student/payments/{order_id}`. Provider webhooks are received at `POST /payments/webhooks/{provider}` through the same-origin Next.js API gateway. The gateway explicitly forwards only the required signed webhook headers and raw request body.

Razorpay uses its Orders API, Standard Checkout, HMAC checkout/webhook signatures and payment fetch verification requiring **captured** status and matching amount/order/currency. Cashfree uses its Orders API and hosted SDK, HMAC-signed webhooks and Get Order verification requiring **PAID** status and matching amount/currency. Both adapters consult credentials in Railway environment variables. A successful provider API verification atomically marks the order paid and inserts the course `Enrollment` granting access to member paid exams. The selected provider is stored per order, so later configuration changes cannot change the verifier used for an earlier order. Existing paid enrollment remains valid if checkout is later disabled.

Enabling payments is gated on all required credentials and explicit admin action; no merchant secrets are accepted from the browser. Operator setup, test-mode and transaction verification are needed before any live commercial use.


## Phase 1 payment reliability

Revision `0011_payment_reliability` extends payment_orders with `request_key`, `next_check_at`, `attempt_count` and `updated_at`. It extends the state CHECK and adds `payment_webhook_events` (deduplicated signed inbox) and `payment_transitions` (append-only state changes). The original settings and purchase data are preserved.

Checkout requests use the `Idempotency-Key` HTTP header, scoped to an authenticated student, validated by a database unique constraint. The browser retains the key across requests; new key requests are blocked while any prior order for that student and course is unresolved. Provider creation never blindly retries on timeout: Razorpay recovery looks up merchant receipt; Cashfree recovery uses its merchant order ID. Unresolved orders enter a `review` state, not `failed`.

Webhooks are verified against the raw payload and enqueued before 2xx acknowledgement; event deduplication uses Razorpay event ID or authenticated Cashfree payload hash. A periodic worker in the FastAPI application processes due events and payment orders, using PostgreSQL row claims (`SELECT ... FOR UPDATE SKIP LOCKED`) and bounded exponential backoff with jitter. Provider verification is performed against the previously selected provider for each order. Successful verification atomically commits `paid`, the student entitlement and its audit transition. Unknown states remain eligible for future reconciliation; no automatic re-charge or unsafe time-based closure.

Administrative endpoints `GET /admin/payments/orders` and `POST /admin/payments/orders/{id}/reconcile` allow controlled observation and read-only provider reconciliation, not manual financial override. Normal student reconciliation continues even when the global payment enable flag is OFF. Provider failure/review cases require operational supervision.


### Phase 2 finance subsystem

`backend/app/payment_finance.py` defines `FinanceJournal` and `FinancePosting` (two-sided INR-paise ledger, unique source), `PaymentRefund` (provider-referenced and independently verified), `PaymentDispute` (unverified operator case), `SettlementEntry` (operator-supplied unverified settlement evidence), `PaymentAudit` (append-only application-level event log), `PaymentOutbox` (durable internal publication record), `PaymentAlert` (deduplicated exception), and `PaymentSupportCase`. `0012_finance_controls` adds all tables.

`grant_if_paid` invokes `record_capture` prior to its commit, ensuring the payment state transition, course enrollment, balanced ledger journal, audit event and outbox notification are written atomically. Refund records do not cause monetary operations. Admin records a provider-issued refund ID, then `verify_refund` performs read-only provider lookup and journals the amount only on independently verified successful completion. The periodic worker performs safe read-only checks and raises Admin alerts. Partial refund journal entries do not automatically revoke exam entitlements. Disputes and settlements remain labeled `reported_unverified`/`unverified` until provider/bank evidence is verified; no artificial financial posting results from operator input.

Admin API routes: `GET /admin/payments/finance`, `POST /admin/payments/orders/{id}/refunds`, `POST /admin/payments/refunds/{id}/verify`, `POST /admin/payments/orders/{id}/disputes`, `POST /admin/payments/settlements`, `GET /admin/payments/orders/{id}/audit`, `GET /admin/payments/outbox`, `GET /admin/payments/support`, `PUT /admin/payments/support/{id}`, `POST /admin/payments/alerts/{id}/acknowledge`. Student-owned support: `POST /student/payments/{id}/support`.

The outbox is currently a durable event producer with an inspection UI, not a completed external notification delivery service. Settlement records have arithmetic and identity checks but are not bank-settlement confirmations. Subsequent work must add external reconciliation, balance reconciliation against PSP/bank reports, and notification delivery before real-money certification.


The student-only `GET /student/finance/history` endpoint returns each authenticated student's payment order, refund statuses and support case summaries. `GET /admin/payments/journals` provides read-only journal and posting details, including a debit=credit check; neither endpoint exposes PSP secrets or raw banking identifiers.

### Staff deletion and shared catalogue management

The staff-only catalogue snapshot is `GET /staff/catalogue`. Both staff roles use `POST /staff/catalogue/papers`, `PUT /staff/catalogue/papers/{paper_id}` and `PUT /staff/catalogue/exams/{exam_id}`; existing /admin/catalogue aliases retain their administrator-only authorization. All mutations verify the request origin.

DELETE routes: `/staff/subjects/{id}`, `/staff/exam-categories/{id}`, `/staff/exams/{id}?revision=N`, `/staff/exam-sets/{id}?revision=N`, `/staff/catalogue/papers/{id}` and `/staff/catalogue/exams/{id}?category_id=N` (unlink category only). Success returns 204; unauthenticated/unauthorized callers receive 401/403, absent rows 404, and stale revisions or dependent records 409. Deletes lock the parent row, check dependencies, and commit atomically; existing FK constraints and rollback on integrity errors prevent orphaned records under concurrency. Exam start and checkout lock the exam/course row for the duration of attempt/order creation, respectively; enrollment already locks the course. No schema change or data reset is needed. Only owned exam questions or set membership/promotional rows are deleted along with an eligible parent; there is no cascading deletion of student or payment history.


### Idle sessions and administration audit

Migration `0013_sessions_audit` adds two tables without rewriting existing data. `login_sessions` stores random per-login IDs, user FK (cascade on user removal), server epoch seconds for last input and absolute expiry. JWT signature, session version, session ID and both expiry conditions are checked for every protected call. A conditional SQL UPDATE advances activity monotonically and cannot revive expired/revoked login sessions. Logout removes the server-side record; old cookies cannot replay it. Expired rows are pruned during login. The React input monitor sends a throttled activity update only for genuine visible-tab input; GET status/focus checks do not extend inactivity.

`audit_trail` is append-only through the application, with descriptive event text, action, entity type/ID, actor ID/label/role snapshot (no foreign keys to deletable entities), and UTC event time. Audit writes share the business transaction, including publication and deletion operations. GET `/admin/audit` is admin-only, read-only, bounded to 100 rows with keyset pagination and filters. No historical records are fabricated; no secrets or exam answers are stored. Dedicated financial journals and provider audit remain authoritative for financial reconciliation.

### Bilingual Excel question authoring (no migration)

`backend/app/exam_workbooks.py` registers three protected staff routes: GET `/staff/exam-workbook/template` returns the two-sheet sample generated with a current catalogue subject; POST `/staff/exam-workbook/preview?default_positive=1&default_negative=0.25` consumes raw XLSX bytes with the spreadsheet MIME type and returns validated SectionInput-shaped sections plus summary counts (no DB writes); GET `/staff/exams/{id}/workbook` exports saved content including the answer key for staff only. All require admin/teacher session; POST verifies origin. The same-origin gateway and backend cap uploads at 5 MiB while reading, including chunked requests; the ZIP is capped at 150 entries and 32 MiB expanded, and macros, encrypted/embedded objects and external workbook links are rejected. openpyxl read-only parsing, defusedxml, bounded rows/columns and explicit formula/error rejection constrain the text-only import; no files are persisted or formulas evaluated. Generated cells use literal-text types to prevent formula injection. Errors identify worksheet, row and column. Downloads preserve safe attachment/no-store headers. The optional `excel_imported` flag from the editor is informational audit metadata on the normal transactional create/update; authoritative exam validation, revision locking, subject references and published/attempt guards are unchanged. Neither the schemas nor student APIs change.

### Staff editor presentation

The shared `ConfigurableTable` renders every column in a fixed-layout resizable table; width preferences are browser-local by list ID and previous visibility arrays are ignored. Compact editor sections preserve draft state while navigating between details, questions, Excel import and promotional controls. Exam-set selection helpers scope the available list by category and search, preserve ordered IDs and enforce the existing 100-member/free-versus-paid constraints for immediate UI feedback. The existing API remains authoritative for eligibility and publication. No migration is needed.

The admin-only, origin-checked PUT `/staff/exam-categories/{id}/status` accepts a strict boolean `active`, locks the category row and changes visibility only. It preserves concurrent name/description edits and writes an audit entry transactionally for real status transitions, without creating duplicate entries for repeated requests. The previous full category editing route remains supported. No schema change.
