# examApp — Development instructions

## Start here

Read [REQUIREMENTS.md](REQUIREMENTS.md), [ARCHITECTURE.md](ARCHITECTURE.md), [ROADMAP.md](ROADMAP.md), [CHANGELOG.md](CHANGELOG.md) and [README.md](README.md). Inspect the current repository and tests before modifying behavior. GitHub is the project source of truth; verify current branch, implementation and deployment state rather than relying only on old chat history.

## Branch and delivery

- Repository: hihiren131/examApp.
- Default working/deployment branch: feature/role-based-login. Do not modify main, merge into main or change Railway's source branch unless the project owner explicitly requests it for that task.
- Keep changes focused and backward compatible. Never force-push or discard others' changes. Check current head and working tree before edits; review the diff before committing.
- Railway automatically deploys pushes to the feature branch. Treat every push as a change to the public test environment. Verify deployment status, health and relevant behavior after runtime changes; do not claim successful deployment without actual evidence.
- No paid hosting upgrades, destructive operations or access changes without explicit approval.

## Development conventions

- Next.js App Router/React/TypeScript frontend, FastAPI/Python backend, SQLAlchemy/PostgreSQL/Alembic database. Preserve the same-origin gateway; no client-side direct backend URLs or secrets.
- Enforce roles, ownership, origin and validation on the server, not just UI. Do not leak live answer keys, credentials, JWTs or personal data. Preserve exact scoring and deadline semantics unless changed by owner.
- Keep interface responsive, accessible and distinct; support Unicode Gujarati text. Avoid adding unrelated product areas or inventing requirements. Clarify ambiguities that materially affect business logic.
- Use transactional updates, PostgreSQL row locks and current revisions for concurrent operations. Preserve historical exam records; no manual changes to published question data once attempts exist.
- Add reviewed Alembic revisions for schema changes; do not edit already-applied revisions. Regenerate database/schema.sql with backend scripts. Never wipe a volume, reset a shared database or seed known passwords into a hosted deployment.
- Local demo accounts are explicitly opt-in; unique credentials for real/test hosted users. Store secrets in .env or Railway variables, not Git, logs, screenshots or documentation. Do not print the hosted admin password.

## Checks

From repository root, set local database/secrets as described in README, then use:
```bash
docker compose up --build
cd frontend
npm ci
npm run build
# In a separate terminal from repository root:
cd backend
python -m pip install -r requirements.txt httpx
python -m unittest discover -s tests -v
python -m scripts.generate_schema --check
```

For schema changes, also run Alembic upgrade/check against an isolated PostgreSQL database. SQLite tests do not replace PostgreSQL concurrency tests. Test at desktop and mobile widths; for student changes cover correct/wrong/blank/multi-select scores, review, resume, timer expiry, duplicate submission and authorization. Do not run load_test.py against a real student database: it creates persistent test accounts/exams/attempts. Confirm dedicated test environment and use incremental load.

## Documentation and handoff

- Update REQUIREMENTS for approved business rules; ARCHITECTURE for APIs/schema/deployment; CHANGELOG for delivered changes; ROADMAP for pending features; README for setup/build/test changes.
- Report scope, commit/branch, tests actually run, failures/limitations, deployment status and outstanding owner decisions. Do not describe unverified capacity as proven.
- Before starting a new session, these files plus current code and GitHub history provide the project context; use the live Railway dashboard for current runtime state.
