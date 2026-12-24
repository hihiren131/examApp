"""API smoke test using an isolated temporary SQLite database."""
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient


class RoleAccessTests(unittest.TestCase):
    def test_role_permissions_and_upgrade(self):
        with tempfile.TemporaryDirectory() as temp:
            db_file = Path(temp) / "test.db"
            # Simulate version 1's existing schema.
            with sqlite3.connect(db_file) as conn:
                conn.execute("""CREATE TABLE users (
                    id INTEGER PRIMARY KEY, email VARCHAR(320) UNIQUE NOT NULL,
                    password_hash VARCHAR(512) NOT NULL,
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL)""")
                conn.execute("INSERT INTO users(email,password_hash) VALUES (?,?)",
                             ("existing@example.com", "placeholder-hash"))
                # Previous application release did not have subjects or exam revisions.
                conn.execute("""CREATE TABLE exams (
                    id INTEGER PRIMARY KEY, code VARCHAR(80) UNIQUE NOT NULL,
                    title VARCHAR(200) NOT NULL, description TEXT NOT NULL,
                    duration_minutes INTEGER NOT NULL, published BOOLEAN NOT NULL)""")
                conn.execute("""CREATE TABLE exam_sections (
                    id INTEGER PRIMARY KEY, exam_id INTEGER NOT NULL REFERENCES exams(id),
                    title VARCHAR(150) NOT NULL, position INTEGER NOT NULL,
                    UNIQUE(exam_id, position))""")
                conn.execute("INSERT INTO exams VALUES (1, 'legacy-draft', 'Historic draft', '', 20, 0)")
                conn.execute("INSERT INTO exam_sections VALUES (1, 1, 'Quantitative aptitude', 1)")
            os.environ.update(
                DATABASE_URL=f"sqlite:///{db_file}",
                JWT_SECRET="test-only-secret-" + "x" * 48,
                ADMIN_EMAIL="owner@example.com",
                ADMIN_PASSWORD="admin-test-password",
                FRONTEND_ORIGIN="http://localhost:3000",
                COOKIE_SECURE="false",
                SEED_DEMO_USERS="false",
            )
            from app.main import app, engine, SessionLocal, User, password_hash
            from sqlalchemy import select
            try:
                with TestClient(app) as admin:
                    self.assertEqual(admin.get("/admin/users").status_code, 401)
                    data = {"email": "owner@example.com", "password": "admin-test-password", "role": "admin"}
                    self.assertEqual(admin.post("/auth/register", json=data).status_code, 404)
                    self.assertEqual(admin.post("/admin/users", json=data).status_code, 401)
                    self.assertEqual(admin.post("/auth/login", json={**data, "role": "student"}).status_code, 401)
                    response = admin.post("/auth/login", json={k:v for k,v in data.items() if k != "role"})
                    self.assertEqual(response.status_code, 200)
                    self.assertIn("HttpOnly", response.headers["set-cookie"])
                    self.assertEqual(response.json()["role"], "admin")
                    self.assertEqual(admin.get("/auth/me").json()["role"], "admin")
                    self.assertEqual(admin.post("/admin/users", json={**data, "role": "unrecognized"}).status_code, 422)
                    self.assertEqual(admin.post("/admin/users", json={**data, "email": "bad-origin@example.com"},
                                            headers={"Origin": "https://untrusted.example"}).status_code, 403)
                    for role in ("student", "teacher", "admin"):
                        account = {"email": f"{role}@example.com", "password": "user-test-password", "role": role}
                        created = admin.post("/admin/users", json=account)
                        self.assertEqual(created.status_code, 201)
                        self.assertNotIn("password", created.json())
                        self.assertEqual(created.json()["role"], role)
                        self.assertEqual(admin.get("/auth/me").json()["email"], data["email"])
                        self.assertEqual(admin.post("/admin/users", json=account).status_code, 409)
                        other = TestClient(app)
                        self.assertEqual(other.post("/auth/login", json={k:v for k,v in account.items() if k != "role"}).status_code, 200)
                        self.assertEqual(other.get("/auth/me").json()["role"], role)
                        if role != "admin":
                            self.assertEqual(other.get("/admin/users").status_code, 403)
                            self.assertEqual(other.post("/admin/users", json={
                                **data, "email": "intruder@example.com"
                            }).status_code, 403)
                            self.assertEqual(other.post("/auth/login", json={**account, "role": "admin"}).status_code, 401)
                        self.assertEqual(other.post("/auth/logout").status_code, 200)
                        self.assertEqual(other.get("/auth/me").status_code, 401)
                        other.close()
                    accounts = admin.get("/admin/users").json()
                    self.assertEqual(len(accounts), 5)
                    self.assertEqual(next(u for u in accounts if u["email"] == "existing@example.com")["role"], "student")
                    with SessionLocal() as db:
                        teacher = db.scalar(select(User).where(User.email == "teacher@example.com"))
                        self.assertNotEqual(teacher.password_hash, "user-test-password")
                        self.assertTrue(password_hash.verify("user-test-password", teacher.password_hash))
                    from exam_checks import check_student_exam_flow
                    check_student_exam_flow(self, app, admin)
                    from authoring_checks import check_authoring
                    check_authoring(self, app, admin)
                    self.assertEqual(admin.post("/auth/logout").status_code, 200)
                    self.assertEqual(admin.get("/admin/users").status_code, 401)
                with TestClient(app) as restarted:
                    self.assertEqual(restarted.post("/auth/login", json=data).status_code, 200)
                    self.assertEqual(len(restarted.get("/admin/users").json()), 6)
            finally:
                engine.dispose()


if __name__ == "__main__":
    unittest.main()
