# examApp — Functional requirements

Baseline: 24 December 2026. This document describes the implemented examination MVP unless explicitly marked as planned. Changes to business rules require agreement from the project owner.

## Purpose and users

A web application for conducting online practice examinations, initially for approximately 100 test users, with support for Gujarati and English question text. It is not yet certified for high-stakes examinations or 100 simultaneous live candidates.

| Capability | Admin | Teacher | Student |
|---|---|---|---|
| Sign in/out using username or email | Yes | Yes | Yes |
| Create/list user accounts (staff management) | Yes | No | No |
| Public self-registration (student role only) | — | — | Yes |
| View/add/edit/delete unused subjects | Yes | Yes | No |
| Create/edit/delete unused exam categories | Yes | Yes | No |
| Archive/restore exam categories | Yes | No | No |
| Create/edit/duplicate/publish/delete eligible exams | Yes | Yes | No |
| Create/edit/delete eligible exam sets | Yes | Yes | No |
| Catalogue management (exam assignments and previous papers) | Yes | Yes | No |
| View published exams, attempt and receive own results | No | No | Yes |

Public signup creates only student accounts; only administrators can create accounts with other roles. The server verifies credentials and determines the stored role. Signup requires unique case-normalized username and email, full name in English (A–Z, spaces, periods, apostrophes or hyphens), phone, password (12–128 characters), country, and a state/region when ISO subdivisions exist. Signup and account screens are English-only; language selection is limited to exam content. India (IN) and Gujarat (IN-GJ) are selected initially; the country controls the state list. Phone numbers are validated and stored in E.164 format. Existing accounts retain optional profile fields and can still sign in. An administrator may independently enable or disable email OTP and CAPTCHA (default off in the test environment). When OTP is enabled, new student signups require an expiring, one-use email code before account creation; when disabled, new email addresses are not marked verified. Password recovery is available only for verified students while OTP is enabled, and always requires proof of email ownership. Existing and staff-created accounts may sign in as before; they are not implicitly verified. Phone ownership verification is not implemented. CAPTCHA applies to public sign-in, registration, code requests and password recovery, not authenticated exam actions. Rate limits remain in force regardless of switches. Only an administrator confirming their own password can change the security flags. Teachers currently share all staff-managed subjects and exams; teacher ownership restrictions and account management beyond creation/listing are not implemented.

## Subject catalogue

Default subjects (seeded idempotently by migration):
- Maths
- History (with special reference to Gujarat)
- Cultural Heritage (India & Gujarat)
- Indian Polity, Constitution, Social Justice & International Relations
- Reasoning & General Mental Ability
- Indian & Gujarat Economy and Planning
- Geography (Physical, Indian, and Gujarat)
- Science, Technology & Environment
- Current Events

Staff can add, search and edit subjects, including description; names must be unique case-insensitively. Historical section titles are retained when a subject is renamed.

## Exam authoring

1. Staff create a draft with title, optional description, active examination category, access type (Free or Paid), duration in minutes, and optional compatible draft exam set. Access types live in a database-backed policy catalogue independently of examination categories.
2. Each exam has ordered sections, each referencing a subject; each question inherits that subject. Staff may add/remove/reorder sections and questions.
3. Each question has an English prompt and may additionally have a Gujarati prompt, Gujarati option labels and Gujarati explanation. A Gujarati question is usable only when its prompt and every option are translated. Each question has a prompt, single-select or multi-select MCQ type, 2–20 distinct options, correct option(s), positive marks, nonnegative wrong-answer deduction (two decimal places) and optional solution/explanation.
4. Single-select requires exactly one correct option; multi-select supports multiple selections. No typed/free-text answers in this MVP. Total questions and maximum marks are calculated from the question structure. Limits: up to 500 questions and 100 sections.
5. Staff can save incomplete drafts and open Edit directly beside the exam name; publication validates complete questions and nonempty sections. Published exams are visible to students and read-only. An unused published exam can return to draft; after any attempt, duplicate to edit a new exam version. Duplication never copies responses or scores. Concurrent edits must use the latest revision.

## Student exam workflow

- Sign in, view published exams and attempt status (available, in progress, finalized). Free exams may be taken again after the previous attempt has been finalized. An active attempt must always be resumed, never duplicated. Paid exams are visible but locked until purchasing/access entitlement rules are implemented.
- Review two instruction screens, choose English or Gujarati question language (when complete Gujarati translations are available), and explicitly agree before starting. The choice is saved on the attempt and cannot change on resume; older attempts default to English. Start stores a server UTC deadline; a second start resumes the existing attempt.
- Display exam title, section navigation, question number/type, positive and negative marks, and persistent countdown. Support single- or multi-select controls.
- Navigate previous/next or the exam-wide question palette with continuous numbering and automatic section switching; save answers, clear response, mark/unmark review; visually distinguish not visited, unanswered, answered, review only, and answered for review. Answered marked-for-review questions are graded.
- Save selections immediately on the server. Refresh/reconnect/sign-out cannot reset the deadline or create an additional concurrent attempt. Free exams allow sequential attempts with independent start/deadline, responses, score and result; historical attempts remain reviewable. Other types follow the policy catalogue.
- Student can submit manually; at time expiry, finalization is automatic even if the browser closes, while the server is running. Late writes are rejected; after downtime overdue attempts finalize on restart. Only persisted pre-deadline choices count.
- After finalization, show overall score/maximum, correct/incorrect/unattempted totals, accuracy, rank, percentile, section breakdown and solution analysis filtered by all/correct/incorrect/unattempted/review. Never transmit correct answers before finalization.

## Scoring

For each question: exact selected-set match = positive marks; empty set = zero; any nonempty mismatch = negative of configured deduction (including incomplete multi-select). Zero deduction is allowed; total scores may be negative. No partial credit. Accuracy = correct / attempted (zero when no attempt answers). Rank uses competition ranking with ties; percentile is percentage of finalized attempts scoring strictly below the attempt (free retakes are counted as distinct attempts). Rank/percentile can change as others finish.

## Non-functional requirements

- Responsive interface, readable Gujarati text, keyboard-accessible controls and clear exam status.
- Server-side authorization, attempt ownership, validation, secure HTTPS cookies in hosted mode, no public backend/database, no answer keys during live attempts.
- PostgreSQL provides durable user, exam and attempt data. Schema changes via Alembic; preserve existing records and back up before migration.
- Time is server-authoritative; submissions are idempotent; concurrent attempt transitions are serialized by PostgreSQL row locks.
- Test with synthetic data before admitting real users. 100 test accounts is a target, not a capacity guarantee.

## Future scope

See [ROADMAP.md](ROADMAP.md). New features such as assignments, subscriptions, retakes, partial grading, question banks, question images, per-section timing and proctoring require explicit business rules before implementation.

- Active student exam uses a compact full-window test layout, with blue section tabs, plain answer controls, bottom navigation and an exam-wide status palette; narrow screens stack the panels.

## Public discovery and test series (catalogue)

The English-only public home is accessible without sign-in and lists only published exam and course metadata (no questions, options, or solutions). Visitors can filter by staff-configured exam category, search by name/description and filter free/paid offerings. Login from an offering returns a student to the selected course or exam list. Existing exams remain available without a category. An exam may be assigned to one direct category; a course belongs to one category and contains an ordered list of existing exams.

Administrators and teachers may create and edit exam category names/descriptions using the shared Exam categories dashboard. Only administrators may archive/restore categories. Category rows offer direct Archive/Restore buttons and all staff can filter by All, Active or Archived. The visibility-only action retains category metadata and linked records and records an audit entry when status changes. Both staff roles may use the Catalogue management screen to edit/remove category assignments and manage previous-paper references. Categories are shared across staff; names must be unique case-insensitively. Both administrators and teachers may categorize their draft exams in the authoring workflow and create, edit and publish exam sets. A set can contain up to 100 ordered exams of its category, including drafts while the set is a draft. Saving a new exam with an optional set adds it atomically and updates the set revision. A course is a free or paid test series; draft courses are invisible to visitors, and publication requires at least one published exam. Free courses may contain only exams not requiring access. Published course membership and access type are immutable in this release, and an exam linked to a published course cannot return to draft. Create a new course/exam for revisions. Free course enrollment is idempotent, and enrolled students can see completed/existing exams in My courses. Individual free exams remain open to all students regardless of enrollment, including demos listed in paid courses. Paid course and exam payment/access grants remain disabled; no checkout or real charges are introduced. Existing scoring, attempt history and English/Gujarati exam content selection are unchanged.

### Gujarat government preparation and previous papers
The public catalogue defaults to six Gujarat government exam groups: GPSC, GSSSB, GPSSB, GPRB, SEB (TET/TAT), and Gujarat High Court. Administrators and teachers may create/edit categories; administrators alone may hide/restore them, preserving existing exam or course relationships. Banking and Railway are archived. Previous papers are searchable by category, year and title, separate from timed exams; each record links to an external source (official portal when available, otherwise labelled third-party archive). Administrators and teachers can add, edit, hide and delete paper references. Do not copy or rehost third-party question paper PDFs without permission.

### Sample practice exam
The expanded free practice test retains the seven original questions and adds three Gujarati, three English and four Reasoning questions. Language-specific sections remain in their respective languages regardless of exam-language preference. Previous attempts must remain unchanged.

The catalogue and new-attempt flow expose one current sample test; the old version is history-only, with existing attempts resumable and reviewable.

### Exam set presentation and pricing

Admin and Teacher may configure an optional cover image (static PNG/JPEG/WebP ≤2 MiB and ≤16 MP), description, up to four unique searchable tags (24 characters each), up to five highlights (80 characters each), original INR price and optional lower sale price (integer paise, maximum ₹100,000, both positive). A free set cannot have prices; an unpriced paid set shows pricing coming soon. Percent off is derived from the displayed amounts, not an independent editable claim. Cards show the real exam and question counts, optional free previews, and an original examApp cover when no image is uploaded. Published set presentation may be edited with a current revision without changing title, category, access type, membership, enrollments or results. Payment remains disabled.


## Admin account management

Administrators can edit another user's email, username and role, assign a replacement password (at least 12 characters), and delete accounts without linked exam, attempt or enrollment history. Accounts appear in Admin, Teacher, Student order and alphabetically within each role. Editing a user's credentials or role revokes existing sessions. Self-deletion and self-demotion are blocked. Deletion is refused for users with linked records; it never cascades into historical exam data. A backup admin may reset the original admin account's password without altering its exams or account ID.


### Admin user management layout

The Users list displays Admin, Teacher and Student accounts in that order. User creation is launched via **Create User** in a modal dialog instead of showing registration inputs in the list view. All columns remain present. Drag header dividers to resize widths; keyboard resizing and per-column reset are supported. Edit and Delete remain available in the Actions column.


### Separate admin dashboards and configurable management lists

Users contains user information and CRUD only. Admin-only Settings contains all current application feature flags (OTP, CAPTCHA and payment enablement) and payment provider configuration. Admin-only Payments contains order recovery and financial operations. Teachers retain the shared content management dashboards; students cannot access any management dashboard. Every management list, workbook preview and student payment history keeps all columns present with independently persisted browser-local widths, draggable header dividers, keyboard resizing and per-column default resets. No column visibility menu remains.

### On-demand content authoring screens

Exam categories, subject catalogues, exam sets and previous papers initially show their existing lists, not an empty create form. Each has a prominent **Create Category**, **Add Subject**, **Create Exam Set** or **Add Previous Paper** action that opens a dedicated in-section editor view. The same editor is reused for Edit, and Save/Cancel returns to the list. Existing validation, publication rules and server-side authorization remain unchanged. Short forms use compact panels and responsive grouped fields; exam details, question authoring and Excel import are separate sections. Exam-set details and promotion are separate sections. Category-scoped searchable exam checkboxes support multiple selections, while included exams can be reordered or removed. Incompatible paid exams are visibly disabled for free sets. Existing selection limits and publication safeguards remain in effect.


## Payment gateway and premium exam sets

- Administrators can control `is_payment_enabled`, disabled by default, and select one of the integrated payment providers (Razorpay or Cashfree) without redeploying code.
- A payment option appears for priced, published paid exam sets only if the flag is enabled and the selected provider has credentials configured. Public visitors must sign in before checkout.
- Payment provider credentials are backend-only environment secrets and never displayed to users or stored in the application database.
- Orders snapshot the agreed INR amount in paise; the backend must check price, active student identity, published status, provider-reported capture/paid status, and matching order/amount before granting access.
- Signed provider webhooks and authenticated student confirmation reconcile orders into an auditable payment ledger; a purchase creates a single course enrollment and unlocks its paid exams without exposing answer keys.
- Disabling checkout stops new purchases but must not revoke previous purchases or prevent already-paid orders being reconciled.
- Refund, dispute, receipt/tax and reconciliation workflows require additional product policy and operator review before commercial launch.


### Phase 1 payment acceptance requirements implemented

A student checkout attempt must carry a stable idempotency key; the database enforces uniqueness and checkout must not issue a second provider create after uncertainty. Payments must progress through validated states and record each change. Signed webhooks are stored before acknowledgement with duplicate detection, while workers must handle out-of-order events by querying the provider and preserving monotonic paid state. A dedicated worker must retry safe verification with bounded exponential backoff/jitter, claim work using database locks, and recover orders without replaying unsafe payment-creation operations. Student access must be granted only as part of an atomic successful payment transition. Uncertain transactions are flagged for review and new charge attempts are blocked until provider evidence resolves them. Administrators may inspect recent orders and initiate a safe verification recheck, but cannot override provider-confirmed payment status.


### Phase 2 financial administration

Admin users can inspect verified payment totals, provider-confirmed refunds, unresolved disputes, settlement evidence, support and alerts; students can report payment issues against their own orders. Successful captures and independently verified refunds produce balanced, unique journal events in INR paise. Refunds can be registered only against paid orders, up to the original captured amount, with provider-issued IDs; the app must never mark an operator-supplied refund or settlement as provider-confirmed solely on user input. All financial actions create audit records. External payment events are persisted transactionally with the purchase. Duplicate refund and dispute references must not lead to duplicate financial postings. Unresolved funds never automatically revoke user entitlement, and payment enablement remains OFF until provider, reconciliation and legal readiness checks pass.

### Staff dashboard deletion

Subjects, Exams, Exam categories, Exam sets and Catalogue management are accessible only to authenticated administrators and teachers. Both roles may edit and delete shared records, subject to existing publication rules and the following safeguards:

- Delete an unused subject or category only; categories linked to exams, sets or previous papers and subjects referenced by exam sections are protected.
- Delete an unused exam (draft or published) only if it is not a built-in sample, has no student attempts and is not included in any exam set. Its own sections, questions, options and category association are removed together.
- Delete an exam set (draft or published) only if it has no enrollment or payment history, including failed or pending orders. Its membership links, cover and promotion are removed; the individual exams and their results remain.
- In Catalogue, delete a previous-paper reference or remove an exam's category assignment without deleting the exam. A set member cannot be uncategorized while its membership requires that category.
- Confirm every deletion, return to the refreshed list, and report conflicts rather than cascading into dependent content or student/financial history. Existing public discovery and student exam access remain separate; user and payment administration stay administrator-only.


## Idle session and audit trail

All logged-in Admin, Teacher and Student sessions expire after five minutes without genuine user input; background requests and the exam timer do not reset inactivity. A server-side per-login idle record and existing absolute 12-hour expiry govern access. Logout invalidates the active login; other devices retain independent sessions. Existing sessions must sign in again once the migration is deployed. Active exam deadlines continue through logout; saved answers can be resumed before the deadline under the existing exam rules.

Staff may save an empty exam set draft, reopen and edit it, and explicitly publish it only when at least one published exam is included and all included exams are published. Only published sets appear in the public/student catalogue. Published or attempted content remains subject to the existing integrity safeguards.

Admin alone may access the read-only **Audit** tab and API. Successful human-initiated management creates, edits, deletes, publication changes and category assignments are recorded transactionally; account signup/recovery and manual financial/settings operations are included. Store ID, action, entity type/ID, descriptive summary, immutable actor ID/label/role and UTC timestamp. Never log passwords, tokens, image data, question text or answer keys. Failed operations roll back the audit entry; historical entries survive record/account deletion. Automated exam answer and provider events retain their dedicated domain logs. Audit history begins when this feature is deployed; no historical backfill.

## Excel question import and export

Admin and Teacher can download an example `Exam_Template.xlsx` from **Exams → Create exam** or an editable draft, adjust the sample rows, upload a workbook and preview all validated questions before appending to the draft. No upload writes exam data; **Save draft** or **Publish exam** remains explicit and uses the existing server revision and integrity checks. Staff can download the last saved questions (including translations and answer keys) from any staff exam detail. Students and guests cannot use any workbook route.

- Plain `.xlsx`, maximum 5 MiB, exactly **English** and **Gujarati** worksheets; allow up to 500 rows of questions and the existing 100-subject/500-question final exam limits. English uses columns `#`, `Subject`, `Question`, `Option A`–`Option D`, `Correct Answers`, and optional `Question Type`, `Positive Marks`, `Negative Marks`, `Explanation`. Gujarati uses `#`, `Question`, `Option A`–`Option D`, optional `Explanation`. For existing longer MCQs, both sheets may include consecutive additional option columns E–T.
- Question IDs are unique positive whole numbers (up to nine digits). Rows are matched by ID, never sheet row position. English rows are grouped by existing subject name (case/whitespace normalized), maintaining first subject appearance and within-subject row order. At least two options, A and B, are required; unused trailing options are blank. Correct answers are comma-separated distinct option letters, e.g. `B` or `A,C`. Question Type is `single` or `multiple`, inferred from answer count if blank; explicit multiple may have one correct answer. Blank marks use editor defaults (initially 1 and 0.25); existing mark validation/scoring applies.
- The Gujarati sheet may be header-only for English-only import. Otherwise every English ID has a matching Gujarati ID; an ID-only row may leave a specific question English-only. If any translation is entered, the Gujarati question and every used option are required; extra translations, mismatched IDs, invalid/duplicate options and formulas are rejected. Existing language availability rules apply.
- Validate the entire file and display sheet/row/column diagnostics, up to 100 errors, without partial import. Append to existing same-subject sections, create missing sections for existing subjects, preserve existing questions and allow normal manual editing. No subject is created automatically, and preview must be explicitly accepted. Saving imported content records the usual transactional create/edit audit with total question count and an editor-reported Excel workflow indicator; no original file, question text or answers are stored in audit.
