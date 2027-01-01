## Direct exam editing and category archive controls

- Moved exam Edit/View controls next to the exam name, and clarified the return-to-draft and duplicate workflows without changing exam integrity safeguards.
- Added All/Active/Archived filter buttons and admin-only Archive/Restore actions. The visibility-only API is audited and preserves category metadata and relationships. No migration required.

## Compact management forms and resizable tables

- Removed the column visibility menu; all table columns remain present with pointer/keyboard resizing, per-column reset and independently persisted browser-local widths.
- Redesigned staff authoring into compact responsive forms, with separate exam details/questions/Excel and exam-set details/promotion sections.
- Added a category-scoped searchable multi-select exam picker with selected ordering, explicit compatibility and empty states. Existing server validation and database schema unchanged.

## Exam set catalogue cards and promotion

- Added staff image upload, description, tags, highlights, INR original and sale prices, calculated discount and responsive live preview. Public/student cards use distinct examApp cover design, actual exam/question counts, and honest pricing. Published set marketing details can be updated without changing memberships. Additive migration 0009_course_presentation.

## Shared exam category dashboard

- Added a dedicated searchable Exam categories dashboard for Admin and Teacher with create/edit and status filters. Archive/restore remains admin-only; existing category IDs and relationships are preserved. No migration required.

## Exam categories and sets

- Required an active category when creating exams; added optional draft set selection and a shared Admin/Teacher Exam sets manager. Sets support ordered membership, category filtering, independent free/paid access and publication validation, using existing tables.

# examApp — Changelog

Log of delivered capabilities, not a formal version release schedule. Historical entries are grouped by feature rather than inventing release numbers or dates.

## Unreleased

- Added bilingual English/Gujarati Excel sample download, validated preview and append-to-draft import in Create/Edit exam, plus staff-only saved question export. Correct answer letters support single/multi-select, subject grouping, configurable default marks and optional solutions; the existing save/publish and audit safeguards remain. No database migration.

- Added durable five-minute idle sessions and automatic sign-out for every role; server-side logout revocation, activity-only heartbeats and absolute expiry retained. Existing users sign in again after upgrade.
- Added admin-only Audit trail with searchable configurable columns, keyset pagination, immutable actor snapshots and transactional entries for human management create/edit/delete/publish operations, signup/recovery and settings/manual finance changes. Additive migration 0013_sessions_audit.
- Made Save draft and Publish set prominent and distinct, protected public catalogue visibility, clarified editing and retained all staff deletion safeguards.

- Separated admin Users, Settings (all feature flags and payment provider), and Payments (recovery and finance). Extended one reusable, browser-persisted column selector to all management lists and student payment history; preserved existing user column preferences and role restrictions. No API or schema change.

- Added Phase 2 financial controls: balanced capture and refund journals, provider-verified refund tracking, dispute case records, unverified settlement entries, payment audit history and transactional internal outbox.
- Added student payment support cases and Admin finance sections for refunds, disputes, settlement evidence, operational alerts, support case handling and outbox inspection.
- Added non-destructive migration `0012_finance_controls`, an audit-safe refund reconciliation tick and mocked-provider financial accounting tests. Automatic bank settlement confirmation, direct refund initiation, and notification delivery remain outside this release; checkout stays disabled.

- Added confirmed Delete actions for staff-managed subjects, exams, categories, exam sets and previous-paper references, plus explicit category-assignment removal. Catalogue management is now shared by Admin and Teacher; students cannot access management routes. Row locks, revisions and dependency checks protect existing exams, attempts, enrollments and payment history. No schema migration.

- Implemented payment reliability Phase 1: idempotent checkout, safe ambiguous-create recovery, enforced payment-state transitions, signed webhook inbox and deduplication, automated background reconciliation with PostgreSQL row claims and bounded backoff/jitter, and atomic paid entitlement.
- Added Admin payment recovery queue and safe manual verification, migration `0011_payment_reliability`, and duplicate/out-of-order/timeout regression tests. Payments remain OFF by default.

- Added opt-in `is_payment_enabled` Admin setting and provider-neutral payment selection (Razorpay/Cashfree), default OFF.
- Added signed webhook and provider-side payment verification, auditable purchase orders, student checkout for priced paid sets and entitlement-based premium exam unlocking.
- Added PostgreSQL migration, schema snapshot and mock-provider API/HMAC tests. No live merchant keys or real transactions are embedded.

- Made **Create Category**, **Add Subject**, **Create Exam Set** and **Add Previous Paper** on-demand editor flows. Their forms no longer load alongside the lists, while existing edit/save/publish actions remain available.

- Replaced the permanent Create Account form on the Admin Users screen with a **Create User** button that opens a keyboard-accessible modal.
- Added configurable user list columns (User ID, Username, Email, Role, Actions), browser-local preference persistence and restore-defaults control.

- Added administrator Edit/Delete controls for users, sorting Admin → Teacher → Student. Admins can reset other account passwords to recover an original admin login. Back-end ownership, origin, session invalidation and referential-history safeguards enforce the rules.

- Prepared independent public catalogue, admin category and test series management, exam associations, and student Browse/My courses/My exams with free enrollment. Paid access remains locked.

- Added independently admin-controlled OTP and CAPTCHA flags (off by default), Brevo delivery, Turnstile validation, security audit events, durable throttling and verified-student password recovery. Migration 0006 preserves existing user data and sessions.

- Added public student-only signup, responsive validated English-only form and name validation, ISO country/state selections defaulting to India/Gujarat, canonical phone validation, and additive Alembic revision 0005 for profile fields.

- Restyled the active student exam to match the reference test interface: full-window layout, compact blue tabs, plain answer options, bottom controls and a light-blue exam-wide navigator.

- Question navigator now displays all exam questions with continuous numbering across sections; selecting a question activates its section while preserving status colours and saved answers.

- Added a database-backed exam-type catalogue (`free` and `paid`) with policy flags; staff select type when authoring or duplicating an exam. Existing exams default to Free.
- Free exams now allow repeat attempts after finalization, preserving each prior attempt, answers, deadlines and results. Added student attempt-history API and UI.
- Paid exams are explicitly locked (no payment or entitlement integration yet), preventing unauthorized free access; active attempts still resume as before.
- Alembic 0004 replaces the old one-attempt uniqueness with numbered history and a partial index preventing concurrent active attempts.

- Redesigned the student question navigator to show all questions in the current section using green (answered), red (visited unanswered), purple (review), purple with green badge (answered and review), and gray (unvisited). Added live status counts, a blue section bar, a responsive seven-column grid, and an active-question indicator. Exam submission remains exam-wide.

- Added student language choice at exam instructions, stored per attempt, with localized question/option/solution API responses.
- Added staff Gujarati translation fields for questions, options and explanations and migration 0003; original practice exam translations backfilled without resetting attempts.
- English remains the default for existing attempts and untranslated exams. Runtime deployment and full test suite still require verification.

## 2026-12-24 — Project documentation

- Added requirements, architecture, changelog, roadmap and development/agent guidelines.
- Indexed documentation from README.
- Documentation-only change; no runtime code or database schema changes.

## 2026-12-24 — Railway test deployment

- Replaced initial failed root build with separate Next.js and FastAPI services from feature/role-based-login, plus private persistent PostgreSQL.
- Configured service-specific Docker roots, HTTPS frontend, runtime private API gateway, database URL reference, health checks and unique admin bootstrap credentials. Public demo users disabled.
- Initial deployment from 2a67d6a: all three services SUCCESS; public /api/ready HTTP 200; browser verification of role selection passed.
- Hosted authenticated workflow and load test remain pending. No paid plan was selected.

## Earlier MVP changes (through commit 2a67d6a)

### Deployment and capacity preparation
- Production standalone Next.js Docker image and same-origin API gateway; private backend/database architecture.
- Managed PostgreSQL URL normalization, secure-cookie mode, readiness endpoints, bounded pool and async API admission control.
- Northflank guide and synthetic exam load-test script. Local PostgreSQL short test completed 100/100 students with two questions; this is not proof of Railway capacity.

### Database and seed data
- Alembic baseline plus optional unique usernames migration; generated fresh-install SQL schema.
- Idempotent default subjects, administrator bootstrap, optional local-only demo users and original practice exam.

### Staff authoring
- Admin/teacher subject dashboard, shared exam builder, single/multi-select question options, per-question marks and deductions, draft editing, publishing, revision conflict handling and duplication.
- Preserved historical exam content and scores when subjects change.

### Student examination
- Published exam list, instructions and acknowledgment, timer/deadline, response persistence, section/question palette, review marks, clear response, submission/expiry.
- Server-side scoring, result overview/sectional summary, rank/percentile, solution filters.

### Authentication
- Next.js, FastAPI and PostgreSQL starter; Admin, Teacher, Student sign-in, admin-only account list and creation.
- Hashed passwords, signed HttpOnly cookie, server-side permissions.

For precise commit history use GitHub's commits view; for open work see [ROADMAP.md](ROADMAP.md).

### Gujarat-focused catalogue
- Added GPSSB and Gujarat High Court, renamed Police and PSI to GPRB and TET and TAT to SEB (TET/TAT), archived Banking/Railway.
- Added 12 previous-paper source references across the six default categories and a public/student Previous Papers view.
- Admins can add/edit/hide categories and paper references. Migration 0008 preserves existing records.

### Expanded practice sample
- 17 questions across five sections; Gujarati and English subject sections and extra bilingual Reasoning questions. Twenty minutes, unchanged free-retake and mark policies. Original practice-01 and attempts preserved.

- Consolidated sample discovery into one Try sample test entry. Older sample attempts remain accessible; new starts use the 17-question version.

- Added Student **My payments** history with provider-verified refund states and support case reporting; added Admin **Ledger** tab for inspecting balanced financial postings.
