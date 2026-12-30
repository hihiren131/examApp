"""Exercise the CLI, fresh database, demo account logins, and repeat startup."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class MigrationTests(unittest.TestCase):
    def test_fresh_migration_and_demo_accounts(self):
        backend = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as temp:
            env = dict(os.environ, DATABASE_URL=f"sqlite:///{Path(temp) / 'fresh.db'}",
                       JWT_SECRET="migration-tests-only-" + "x" * 40, SEED_DEMO_USERS="true",
                       SEED_DEMO_EXAM="false", ADMIN_EMAIL="", ADMIN_USERNAME="", ADMIN_PASSWORD="")

            def run(*args):
                result = subprocess.run([sys.executable, *args], cwd=backend, env=env,
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                return result.stdout

            run("-m", "alembic", "upgrade", "head")
            self.assertIn("0011_payment_reliability", run("-m", "alembic", "current"))
            run("-m", "alembic", "check")
            run("-c", """
from sqlalchemy import select, func
from app.main import app, SessionLocal, User, password_hash
from app.seed_users import DEMO_USERS, seed_demo_users
from fastapi.testclient import TestClient
from app.exams import Subject
with SessionLocal() as db:
    assert db.scalar(select(func.count()).select_from(User)) == 0
    assert db.scalar(select(func.count()).select_from(Subject)) == 9
with TestClient(app) as client:
    for username, password, role in DEMO_USERS:
        response = client.post('/auth/login', json=dict(username=username, password=password, role=role))
        assert response.status_code == 200, response.text
        assert response.json()['username'] == username
        assert response.json()['role'] == role
        assert client.get('/admin/users').status_code == (200 if role == 'admin' else 403)
        assert client.post('/auth/logout').status_code == 200
    response = client.post('/auth/login', json=dict(email='admin@example.com', password='password@1234', role='admin'))
    assert response.status_code == 200, response.text
    assert client.post('/admin/users', json=dict(email='new@example.com', username='fresh', password='test', role='student')).status_code == 422
    response = client.post('/admin/users', json=dict(email='new@example.com', username='Fresh', password='my-test-password', role='student'))
    assert response.status_code == 201, response.text
    assert response.json()['username'] == 'fresh'
    assert client.post('/admin/users', json=dict(email='other@example.com', username='FRESH', password='my-test-password', role='student')).status_code == 409
with SessionLocal() as db:
    original = {u.username: u.password_hash for u in db.scalars(select(User))}
    assert len(original) == 7
    for username, password, role in DEMO_USERS:
        assert original[username] != password and password_hash.verify(password, original[username])
    user = db.scalar(select(User).where(User.username == 'ravi'))
    user.password_hash = password_hash.hash('changed-test-password')
    db.commit()
    original['ravi'] = user.password_hash
seed_demo_users()
with TestClient(app) as client:
    assert client.post('/auth/login', json=dict(identifier='RAVI', password='changed-test-password', role='student')).status_code == 200
with SessionLocal() as db:
    assert {u.username: u.password_hash for u in db.scalars(select(User))} == original
""")
            run("-m", "alembic", "upgrade", "head")

    def test_course_presentation_upgrade_preserves_existing_sets(self):
        backend = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as temp:
            env = dict(os.environ, DATABASE_URL=f"sqlite:///{Path(temp) / 'course.db'}",
                       JWT_SECRET="course-migration-test-" + "x" * 40)
            def run(*args):
                result = subprocess.run([sys.executable, *args], cwd=backend, env=env, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            run("-m","alembic","upgrade","0008_gujarat_papers")
            run("-c", """
from app.main import engine
from sqlalchemy import text
with engine.begin() as conn:
    cid=conn.scalar(text("select id from exam_categories where name='GPSC'"))
    conn.execute(text("insert into courses (id,category_id,title,description,access_type,published,revision) values (91,:cid,'Existing set','Kept','paid',true,7)"),{'cid':cid})
""")
            run("-m","alembic","upgrade","head")
            run("-m","alembic","check")
            run("-c","""
from app.main import SessionLocal
from app.catalogue import Course, CoursePresentation, CourseCover
with SessionLocal() as db:
    c=db.get(Course,91)
    assert c.title=='Existing set' and c.description=='Kept' and c.published and c.revision==7
    assert db.get(CoursePresentation,91) is None and db.get(CourseCover,91) is None
""")

    def test_adopt_precreated_schema_without_losing_data(self):
        backend = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as temp:
            env = dict(os.environ, DATABASE_URL=f"sqlite:///{Path(temp) / 'existing.db'}",
                       JWT_SECRET="migration-tests-only-" + "x" * 40)
            result = subprocess.run([sys.executable, "-c", """
from app.main import Base, engine, SessionLocal, User, password_hash
from app.db_migrations import upgrade_database
from sqlalchemy import select, text
# Represent a precreated current SQL snapshot in the SQLite test dialect.
Base.metadata.create_all(engine)
with SessionLocal() as db:
    user = User(email='ravi@example.com', password_hash=password_hash.hash('existing-password'), role='teacher')
    db.add(user)
    db.commit()
    original_id = user.id
upgrade_database()
upgrade_database()
from app.seed_users import seed_demo_users
seed_demo_users()
with SessionLocal() as db:
    user = db.scalar(select(User).where(User.email == 'ravi@example.com'))
    assert user.id == original_id and user.username is None and user.role == 'teacher'
    assert password_hash.verify('existing-password', user.password_hash)
    assert db.scalar(text('SELECT version_num FROM alembic_version')) == '0011_payment_reliability'
"""], cwd=backend, env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
