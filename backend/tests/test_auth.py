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
                    self.assertEqual(admin.post("/auth/register", json=data).status_code, 422)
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
                    # Provision an additional admin without changing the original one.
                    from app.main import provision_secondary_admin
                    os.environ["SECONDARY_ADMIN_EMAIL"] = "second-admin@example.com"
                    os.environ["SECONDARY_ADMIN_USERNAME"] = "secondadmin"
                    os.environ["SECONDARY_ADMIN_PASSWORD"] = "secondary-test-password-unique"
                    try:
                        provision_secondary_admin()
                        provision_secondary_admin()
                        with SessionLocal() as db:
                            second = db.scalar(select(User).where(User.email == "second-admin@example.com"))
                            self.assertEqual(second.role, "admin")
                            self.assertTrue(password_hash.verify("secondary-test-password-unique", second.password_hash))
                            self.assertEqual(db.scalar(select(__import__("sqlalchemy").func.count()).select_from(User).where(
                                User.email == "second-admin@example.com")), 1)
                        with TestClient(app) as second_client:
                            self.assertEqual(second_client.post("/auth/login", json={
                                "identifier":"secondadmin","password":"secondary-test-password-unique"
                            }).status_code, 200)
                            self.assertEqual(second_client.get("/admin/users").status_code, 200)
                        os.environ["SECONDARY_ADMIN_EMAIL"] = "teacher@example.com"
                        with self.assertRaises(RuntimeError):
                            provision_secondary_admin()
                    finally:
                        os.environ.pop("SECONDARY_ADMIN_EMAIL", None)
                        os.environ.pop("SECONDARY_ADMIN_USERNAME", None)
                        os.environ.pop("SECONDARY_ADMIN_PASSWORD", None)
                    # Administrators can edit users and reset another administrator,
                    # but never remove themselves or discard linked student records.
                    self.assertEqual([a["role"] for a in admin.get("/admin/users").json()],
                                     ["admin", "admin", "admin", "teacher", "student", "student"])
                    target = next(a for a in admin.get("/admin/users").json() if a["email"] == "admin@example.com")
                    changed = admin.put(f"/admin/users/{target['id']}", json={
                        "email": "admin@example.com", "username": "adminrecover", "role": "admin",
                        "password": "new-admin-test-password"
                    })
                    self.assertEqual(changed.status_code, 200, changed.text)
                    with TestClient(app) as recovered:
                        self.assertEqual(recovered.post("/auth/login", json={
                            "identifier":"adminrecover", "password":"new-admin-test-password"
                        }).status_code, 200)
                        self.assertEqual(recovered.get("/admin/users").status_code, 200)
                    self.assertEqual(admin.delete(f"/admin/users/{admin.get('/auth/me').json()['id']}").status_code, 409)
                    self.assertEqual(admin.put(f"/admin/users/{admin.get('/auth/me').json()['id']}", json={
                        "email":"owner@example.com", "username":None, "role":"teacher"
                    }).status_code, 409)
                    with TestClient(app) as teacher_client:
                        self.assertEqual(teacher_client.post("/auth/login",json={
                            "identifier":"teacher@example.com","password":"user-test-password"
                        }).status_code,200)
                        self.assertEqual(teacher_client.put(f"/admin/users/{target['id']}",json={
                            "email":"admin@example.com","username":"adminrecover","role":"admin"
                        }).status_code,403)
                        self.assertEqual(teacher_client.delete(f"/admin/users/{target['id']}").status_code,403)
                    # A new account without linked records can be deleted safely.
                    transient = admin.post("/admin/users",json={
                        "email":"temporary@example.com","username":"temporary","role":"student","password":"temporary-password"
                    }).json()
                    self.assertEqual(admin.delete(f"/admin/users/{transient['id']}").status_code,204)
                    self.assertEqual(admin.delete(f"/admin/users/{transient['id']}").status_code,404)
                    from exam_checks import check_student_exam_flow
                    check_student_exam_flow(self, app, admin)
                    student_target = next(a for a in admin.get("/admin/users").json() if a["email"]=="student@example.com")
                    self.assertEqual(admin.delete(f"/admin/users/{student_target['id']}").status_code,409)
                    from authoring_checks import check_authoring
                    check_authoring(self, app, admin)
                    self.assertEqual(admin.post("/auth/logout").status_code, 200)
                    self.assertEqual(admin.get("/admin/users").status_code, 401)
                with TestClient(app) as restarted:
                    self.assertEqual(restarted.post("/auth/login", json=data).status_code, 200)
                    self.assertEqual(len(restarted.get("/admin/users").json()), 7)
                    # Public signup creates only students with validated profile fields.
                    with TestClient(app) as guest:
                        countries = guest.get("/auth/countries").json()
                        self.assertGreaterEqual(len(countries), 249)
                        self.assertIn({"code": "IN", "name": "India"}, countries)
                        india = guest.get("/auth/countries/IN/states").json()
                        self.assertEqual(len(india), 36)
                        self.assertIn({"code": "IN-GJ", "name": "Gujarat"}, india)
                        self.assertIn({"code": "US-CA", "name": "California"}, guest.get("/auth/countries/US/states").json())
                        self.assertEqual(guest.get("/auth/countries/AQ/states").json(), [])
                        self.assertEqual(guest.get("/auth/countries/XX/states").status_code, 404)
                        signup = dict(username="NewStudent", name=" Test Student ", email="newstudent@example.com",
                                      phone="9876543210", password="local-signup-test-password",
                                      country="IN", state="IN-GJ")
                        for field in ("username", "name", "email", "phone", "password", "country", "state"):
                            invalid = {k: v for k, v in signup.items() if k != field}
                            response = guest.post("/auth/register", json=invalid)
                            self.assertEqual(response.status_code, 422, field)
                            self.assertNotIn(signup["password"], response.text)
                        for invalid in ({"username": "x"}, {"name": "123"}, {"name": "પરીક્ષા વિદ્યાર્થી"}, {"name": "Test🙂"}, {"email": "not-email"},
                                        {"phone": "12345"}, {"password": "short"}, {"country": "XX"},
                                        {"state": "US-CA"}, {"role": "admin"}, {"role": "teacher"}):
                            response = guest.post("/auth/register", json={**signup, **invalid})
                            self.assertEqual(response.status_code, 422, response.text)
                            self.assertNotIn(signup["password"], response.text)
                        self.assertEqual(guest.post("/auth/register", json=signup,
                            headers={"Origin": "https://untrusted.example"}).status_code, 403)
                        self.assertEqual(guest.get("/auth/me").status_code, 401)
                        response = guest.post("/auth/register", json=signup)
                        self.assertEqual(response.status_code, 201, response.text)
                        self.assertEqual(response.json()["role"], "student")
                        self.assertEqual(response.json()["username"], "newstudent")
                        self.assertNotIn("password", response.text)
                        self.assertNotIn("phone", response.json())
                        self.assertNotIn("set-cookie", response.headers)
                        self.assertEqual(guest.post("/auth/register", json={**signup,
                            "email": "different@example.com", "username": "NEWSTUDENT"}).status_code, 409)
                        self.assertEqual(guest.post("/auth/register", json={**signup,
                            "email": "NEWSTUDENT@example.com", "username": "different"}).status_code, 409)
                        self.assertEqual(guest.post("/auth/login", json={
                            "identifier": signup["username"], "password": signup["password"]
                        }).status_code, 200)
                        self.assertEqual(guest.get("/admin/users").status_code, 403)
                    with SessionLocal() as db:
                        registered = db.scalar(select(User).where(User.username == "newstudent"))
                        self.assertEqual((registered.name, registered.phone, registered.country, registered.state),
                                         ("Test Student", "+919876543210", "IN", "IN-GJ"))
                        self.assertTrue(password_hash.verify(signup["password"], registered.password_hash))
                        legacy = db.scalar(select(User).where(User.email == "existing@example.com"))
                        self.assertIsNone(legacy.name)
                        self.assertIsNone(legacy.country)
            finally:
                engine.dispose()


if __name__ == "__main__":
    unittest.main()
