import os
import unittest
from unittest.mock import patch

from app.database import application_engine, database_url


class DatabaseConfigTests(unittest.TestCase):
    def test_managed_postgres_urls_use_psycopg(self):
        for prefix in ("postgres", "postgresql", "postgresql+psycopg"):
            with patch.dict(os.environ, {
                "DATABASE_URL": prefix + "://user:p%40ss@internal:5432/db?sslmode=require",
                "DB_POOL_SIZE": "3", "DB_MAX_OVERFLOW": "1", "DB_POOL_TIMEOUT": "10",
            }):
                url = database_url()
                self.assertEqual(url.drivername, "postgresql+psycopg")
                self.assertEqual(url.password, "p@ss")
                self.assertEqual(url.query["sslmode"], "require")
                engine = application_engine()
                try:
                    self.assertEqual(engine.pool.size(), 3)
                    self.assertEqual(engine.pool.timeout(), 10)
                finally:
                    engine.dispose()

    def test_invalid_pool_limit_rejected(self):
        with patch.dict(os.environ, {"DATABASE_URL": "postgresql://host/db", "DB_POOL_SIZE": "0"}):
            with self.assertRaisesRegex(ValueError, "DB_POOL_SIZE"):
                application_engine()


class SecureCloudConfigTests(unittest.TestCase):
    def test_secure_cookie_and_demo_user_protection(self):
        import subprocess
        import sys
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as temp:
            env = dict(os.environ, DATABASE_URL=f"sqlite:///{Path(temp) / 'cloud.db'}",
                       JWT_SECRET="test-secure-cookie-only-" + "x" * 40,
                       FRONTEND_ORIGIN="https://frontend.example", COOKIE_SECURE="true",
                       SEED_DEMO_USERS="false", SEED_DEMO_EXAM="false",
                       ADMIN_EMAIL="owner@example.com", ADMIN_USERNAME="owner",
                       ADMIN_PASSWORD="test-admin-secret-password")
            result = subprocess.run([sys.executable, "-c", """
from app.main import app
from app.seed_users import seed_demo_users
from fastapi.testclient import TestClient
with TestClient(app, base_url='https://frontend.example') as c:
    assert c.get('/ready').status_code == 200
    credentials = dict(identifier='owner', password='test-admin-secret-password', role='admin')
    assert c.post('/auth/login', json=credentials, headers={'Origin':'https://evil.example'}).status_code == 403
    r = c.post('/auth/login', json=credentials, headers={'Origin':'https://frontend.example'})
    assert r.status_code == 200
    cookie = r.headers['set-cookie'].lower()
    assert 'secure' in cookie and 'httponly' in cookie and 'samesite=lax' in cookie
    assert c.get('/auth/me').status_code == 200
    assert c.post('/auth/logout').status_code == 200
    assert c.get('/auth/me').status_code == 401
try:
    seed_demo_users()
except RuntimeError:
    pass
else:
    raise AssertionError('Cloud demo seed must be forbidden')
"""], cwd=Path(__file__).resolve().parents[1], env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
