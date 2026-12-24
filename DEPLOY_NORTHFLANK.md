# Deploy examApp on Northflank (test environment)

Use a separate Sandbox project/database with synthetic data. This guide assumes
one frontend and one backend instance on the same Northflank project; no payment
or paid plan is selected. Verify the dashboard shows the free Sandbox resources
before creating anything. Resource availability and account verification are
controlled by Northflank.

Source: `hihiren131/examApp`, branch `feature/role-based-login`.
Do not import or deploy the main branch. Local development remains supported
with `docker compose up --build`.

## 1. Create the project and connect GitHub

1. Sign in at https://app.northflank.com/ and select the free Sandbox.
2. Connect GitHub in account settings, grant access to `hihiren131/examApp`.
3. Create a project named `exam-app`. Choose an available region near users
   (all services and the database must be in the same project).
4. Use the smallest available free plans. Do not select paid resources.

## 2. Create a private PostgreSQL addon

In the project choose **Addons → Create addon → PostgreSQL**.

- Name: `exam-db`; version: PostgreSQL 16 (if offered).
- Use the included free resources.
- Enable TLS if available; keep **public access disabled**.
- Once running, create a secret group linked to this addon and expose its full
  internal connection string as `DATABASE_URL` to the backend service only.
  If linking is not offered, add the generated connection string as a secret
  runtime environment variable on that service. Preserve the TLS options
  Northflank supplies (e.g. `sslmode=require` for TLS).
- Do not put connection strings, passwords or tokens into GitHub or build args.
  The API and Alembic normalize managed `postgresql://` and `postgres://` URLs
  to the installed psycopg 3 driver.

Do not manually run `database/schema.sql`. On first backend startup Alembic
creates the tables, records `alembic_version` and seeds the nine subjects.
Existing supported schemas are migrated without resetting data.

## 3. Deploy frontend first to obtain the public HTTPS origin

In the same project, create a **Combined service** (build and deploy from Git).

| Setting | Value |
| --- | --- |
| Name | `exam-frontend` |
| Repository | `hihiren131/examApp` |
| Branch | `feature/role-based-login` |
| Build type | Dockerfile / BuildKit |
| Dockerfile path (repository-relative) | `/frontend/Dockerfile` |
| Docker working directory / build context | `/frontend` |
| Target stage | `production` (or default final stage) |
| Instances | 1 |
| Port | HTTP 3000, **public** |
| Runtime environment | `BACKEND_URL=http://exam-backend:8000` |
| Readiness and liveness | HTTP `/healthz` on port 3000 |

Leave the Dockerfile's default start command. The final image contains the
standalone Next.js server and its static assets, runs as a non-root user, and
listens on 3000. No database secret, JWT secret, or build-time public API URL
belongs here. Only the server reads `BACKEND_URL` at runtime.
Northflank resolves private ports by service name within the project.

The frontend can start before the backend: the page and health endpoint work
while API requests return a temporary service-unavailable response. Copy the
generated public HTTPS origin shown on the Networking page (no trailing slash),
such as `https://p01--exam-frontend--...code.run`. This is the URL students use.

## 4. Deploy private FastAPI backend

Create a second **Combined service**.

| Setting | Value |
| --- | --- |
| Name | `exam-backend` (must match the frontend URL above) |
| Repository | `hihiren131/examApp` |
| Branch | `feature/role-based-login` |
| Build type | Dockerfile / BuildKit |
| Dockerfile path (repository-relative) | `/backend/Dockerfile` |
| Docker working directory / build context | `/backend` |
| Instances | 1 |
| Port | HTTP 8000, **private/project-internal only** (disable public and VPC exposure) |
| Startup probe | HTTP `/ready` on 8000, allow at least 120 seconds for migrations/bootstrap |
| Readiness probe | HTTP `/ready` on 8000 |
| Liveness probe | HTTP `/health` on 8000 |

Configure runtime secrets and variables, not build arguments:

| Key | Value |
| --- | --- |
| `DATABASE_URL` | Link the private PostgreSQL connection string from the addon |
| `JWT_SECRET` | New random secret, at least 32 characters; keep private |
| `ADMIN_EMAIL` | Your own test administrator email |
| `ADMIN_USERNAME` | Optional, e.g. `testadmin` |
| `ADMIN_PASSWORD` | A unique strong password (8–128 characters); keep private |
| `FRONTEND_ORIGIN` | The exact generated HTTPS frontend origin, without trailing slash |
| `COOKIE_SECURE` | `true` |
| `SEED_DEMO_USERS` | `false` (required in secure mode) |
| `SEED_DEMO_EXAM` | `true` if you want the original practice exam; otherwise `false` |
| `DB_POOL_SIZE` | `3` as a conservative starting point |
| `DB_MAX_OVERFLOW` | `0` |
| `DB_POOL_TIMEOUT` | `20` seconds |
| `API_MAX_IN_FLIGHT` | `8` initially; queues excess requests before sync worker threads (range 1–24) |
| `AUTH_HASH_CONCURRENCY` | `1` initially on a small free instance |
| `EXAM_EXPIRY_POLL_SECONDS` | `2` (range 1–60) |

Generate a random JWT secret locally, e.g.
`python -c "import secrets; print(secrets.token_hex(32))"`.
Use the Northflank secret group or secret environment field. Avoid logging it.
Changing the secret invalidates existing login sessions; changing bootstrap
password settings does not reset existing admins. Keep the same secret across
redeployments. Demo accounts intentionally have known passwords and are blocked
in secure-cookie mode; create unique accounts using the admin dashboard.

Allow sufficient startup probe time for database availability, migration
and initial password hashing. For readiness, choose a timeout and failure
threshold appropriate for the small instance (e.g. 5–10s, 3 failures, 10s
interval). Liveness should use `/health` rather than the DB readiness probe.
No public backend URL is necessary. Server-based exam expiry runs continuously
in the backend and catches up after restart; the browser and backend enforce
the stored deadline even if finalization is delayed temporarily.

## 5. Verify

- Frontend URL opens and `/healthz` returns `{"status":"ok"}`.
- `/api/ready` on that same public origin returns `{"status":"ready"}`.
  If it returns 503, check backend deployment, private port/service name, and
  DB secret. A 403 on login usually indicates wrong `FRONTEND_ORIGIN`.
- Log in as your test admin. Create separate teacher and student users with
  unique passwords. Verify each role has the intended access.
- Create/publish a short original mock exam with single-/multiple-choice
  questions and negative marks. Check start, refresh/resume, save, review flags,
  submit, results, and server-side expiry after the browser is closed.
- Confirm the login cookie is Secure, HttpOnly, SameSite=Lax, and restricted
  to the frontend host. The browser should only send API requests to
  `/api/...` on that frontend origin; FastAPI verifies the original Origin.
- Ensure no public routes exist for the backend and database. Update the
  exact frontend origin in backend variables if you change the frontend domain.
- Redeploy without changing secrets and confirm users/results persist.

## 6. Load testing (dedicated test deployment only)

The script in [scripts/load_test.py](scripts/load_test.py) uses Python's standard
library; it creates a **new synthetic published exam and new student accounts**
for each run. It generates unique strong passwords and exercises login, listing,
start, every answer save, resume, submission, score validation and logout
through the public frontend gateway. Test records remain in the database;
never run against a production exam or real student database. Reset or remove
the dedicated test project/database only after verifying no needed records
remain. The admin password is prompted (or read from `LOAD_TEST_ADMIN_PASSWORD`
in your own environment); it is not committed or printed.

Start small and increase only when the preceding run passes. Replace the URL
and username with your own (the command will prompt for your password):

```bash
python scripts/load_test.py --url https://YOUR-FRONTEND-HOST --admin testadmin --users 10 --confirm-test-environment
python scripts/load_test.py --url https://YOUR-FRONTEND-HOST --admin testadmin --users 25 --confirm-test-environment
python scripts/load_test.py --url https://YOUR-FRONTEND-HOST --admin testadmin --users 50 --confirm-test-environment
python scripts/load_test.py --url https://YOUR-FRONTEND-HOST --admin testadmin --users 100 --confirm-test-environment
```

Default 10 questions and 0.5s between answers; use `--questions 150` and realistic
`--think-seconds` to approximate the intended exam load. After the short
workflow test, separately test expiry/reconnect scenarios with a small exam.
Record completed users, request latency (median/p95/max), HTTP errors, CPU/RAM,
database pool saturation and any restarts from the Northflank dashboards.
The Sandbox has no capacity guarantee; 100 registered users does not imply
100 simultaneous exam starts. Do not run multiple backend replicas or a live
timed exam on the free tier without separately validating capacity, backup,
recovery, rate limiting, monitoring and migration/bootstrap operations. The
existing starter does not implement admin password reset, account deletion, or
production session revocation.

References:
- [Build and deploy Docker containers](https://northflank.com/guides/how-to-deploy-a-docker-container-from-a-git-repository)
- [Private/public ports](https://northflank.com/docs/v1/application/network/configure-ports)
- [PostgreSQL addon](https://northflank.com/docs/v1/application/databases-and-persistence/deploy-databases-on-northflank/deploy-postgresql-on-northflank)
- [Health checks](https://northflank.com/docs/v1/application/observe/configure-health-checks)

### Local pre-deployment verification

The production standalone Next.js build, backend automated suite, real
PostgreSQL 16 fresh Alembic migration/schema check, and same-origin gateway
login/cookie/origin/logout checks passed in the development test environment.
On local PostgreSQL and the built frontend, the synthetic script completed
10/10 students with four questions and 100/100 students with two questions
after adding asynchronous request admission control. These are short local
functional burst tests, not a measurement of Northflank Sandbox capacity.
Docker image build/run and the actual hosted HTTPS deployment still require
verification on Northflank; run the staged hosted load tests before UAT.
