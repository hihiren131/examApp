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

Teacher and student dashboards are intentionally minimal; exam, course and subscription functions are not implemented yet.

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
