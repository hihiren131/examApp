"""Excel import preview, download, permissions, save audit and grading."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class WorkbookTests(unittest.TestCase):
    def test_bilingual_import_and_export(self):
        with tempfile.TemporaryDirectory() as temp:
            env = dict(os.environ, DATABASE_URL=f"sqlite:///{Path(temp)/'excel.db'}",
                       JWT_SECRET="local-only-excel-test-secret-"+"x"*40,
                       ADMIN_EMAIL="owner@example.com", ADMIN_PASSWORD="local-admin-password",
                       COOKIE_SECURE="false", SEED_DEMO_USERS="false", SEED_DEMO_EXAM="false",
                       FRONTEND_ORIGIN="http://localhost:3000")
            result = subprocess.run([sys.executable, str(Path(__file__).with_name("workbook_checks.py"))],
                                    cwd=Path(__file__).resolve().parents[1], env=dict(env, PYTHONPATH="."), capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
