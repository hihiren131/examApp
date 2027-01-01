# examApp — Roadmap

Status as of 24 December 2026. Items below are proposed priorities; no dates, costs, or feature commitments are implied without project-owner approval.

## Completed MVP

- [x] Three roles, admin-managed accounts and public student-only signup
- [x] Prefilled subject catalogue and staff subject editing
- [x] Staff exam builder, draft, publish, duplicate
- [x] Single/multiple-select MCQs, per-question positive/negative marks
- [x] Student instructions, timed attempt, autosave, review palette, manual/automatic submission
- [x] Score, rank, percentile, sections, solution analysis
- [x] PostgreSQL schema and Alembic migrations, local sample data
- [x] Docker deployment and Railway initial frontend/API verification

## P0 — Before inviting real test users

- [ ] Authenticated Railway smoke test: create test teacher/student, publish a short exam, verify login permissions, start, refresh/reconnect, save, submit and solution review.
- [ ] Verify deadline expiry with a closed browser and overdue recovery after a controlled restart in a dedicated test environment.
- [ ] Verify backup/restore, persistent data on redeploy and secure configuration; document recovery plan.
- [ ] Validate a realistic hosted load test on a dedicated synthetic database. Run 10, 25, 50 then 100 concurrent students only if prior levels pass; record latency, HTTP failures, memory, CPU, database connection saturation and successful submissions. Use realistic exam size and think times.
- [ ] Monitor trial credit usage, availability, logs and resource limits. No paid upgrades without owner approval.
- [ ] Review dependency vulnerabilities, authentication throttling, session revocation, audit logging, error handling and abuse protection before production exposure.

## P1 — Candidate features, pending requirements

- [x] Public catalogue, exam categories, test series, free enrollment and student discovery dashboard (prepared; hosted deployment pending).
- [x] Shared Admin/Teacher exam set management, category and optional draft set selection on exam creation.
- [x] Shared Admin/Teacher exam category creation/editing with direct admin-only Archive/Restore buttons and archived status filter.
- [x] Shared staff dashboard deletion with dependency and history safeguards; teacher access to Catalogue management.
- [ ] Published set revisions/archival, teacher assignments and paid entitlement rules.

- [ ] Phone ownership verification, production security review (email OTP/CAPTCHA/rate limits prepared), user editing, staff-managed password reset/rotation, deactivate/reactivate and account lifecycle.
- [ ] Teacher ownership/assignment permissions and access policy.
- [ ] Exam scheduling, exam assignment/batches and publish/unpublish policy.
- [x] Configurable exam type policies and sequential free retakes with history.
- [ ] Purchase/entitlement flow for paid exams, including payment reconciliation and access grants; paid exams remain locked until implemented.
- [ ] Retake comparison and student-based leaderboard definition for exams allowing multiple attempts.
- [x] English/Gujarati question-language selection and translation fields (seeded practice exam translated).
- [x] Bilingual Excel template download, question import preview and export of saved exam questions.
- [ ] Reusable question bank, question media and further translation management/QA.
- [ ] Extended staff results dashboard, exports, question-level analytics, audit history.
- [ ] Mobile UI/accessibility improvements based on student feedback.

## P2 — Later product decisions

- [ ] Course/subscription and payment/entitlement management if confirmed.
- [ ] Optional partial marking, per-section timing/locking, randomized question order, per-question time tracking.
- [ ] Exam integrity/proctoring requirements, privacy consent and data retention.
- [ ] Android/iOS applications only if justified after web MVP evaluation.
- [ ] Production hosting capacity, backup schedule, monitoring/alerts, CI/CD, staging and release process.

## Definition of done

Agree requirements and acceptance criteria; update models/migrations/API/UI and tests as needed; review risks and compatibility; update README and relevant documentation; push to feature/role-based-login and verify hosted deployment. Record incomplete verification honestly. Do not call a feature done solely because a build succeeds.

- Previous papers: review external link availability periodically; add further exam-specific papers and official answer keys where sources and permissions are verified. Importing papers as timed tests is a separate future workflow.

- Sample practice: expanded Gujarati, English and Reasoning questions prepared for the hosted test environment; verify both language modes and original attempts after release.

- Sample consolidation: verify the single current sample entry and historic attempt review after deployment.

- [x] Exam set cover, pricing, tags, highlights and catalogue-card preview.
- [ ] Payment checkout, entitlements, refund rules and object storage migration if image usage grows.


### Payment launch work still required

- Validate both provider adapters against merchant sandbox accounts and webhooks; run a controlled real transaction after compliance review.
- Add operational support: payment retries, refunds/chargebacks, provider-dashboard reconciliation, receipts/invoices/GST policy and payment failure telemetry before commercial rollout.


### Phase 1 handoff and remaining real-money activation gates

Phase 1 infrastructure is implemented. **Not yet completed:** end-to-end verification with merchant Razorpay/Cashfree sandbox accounts, timed network partitions, distributed stress/load testing with multiple Railway containers, actual bank capture/refund evidence, independent settlement reconciliation and merchant-operational signoff. Prioritize staging sandbox certification before enabling real checkout. A `review` state is deliberately non-retryable while provider payment status is uncertain; it requires operator investigation rather than automatic second charge. Refunds, double-entry ledger and post-payment financial operations remain Phase 2.


### Phase 2 follow-up items before live financial certification

Phase 2 code and administration are present, but real money remains disabled. Still needed: provider sandbox testing of actual refund and chargeback flows, automated PSP **bank settlement** imports with match/review/fee posting, support for settlement and tax accounting policies, delivery of durable outbox events to a verified subscriber, external real-time paging/email alerting, deployment/database failure injection, compliance review, access-retention policy on refunds/chargebacks, and a documented manual merchant dispute/refund procedure.
