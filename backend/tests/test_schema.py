"""The committed standalone PostgreSQL DDL must match current ORM models."""
import subprocess
import sys
import unittest
from pathlib import Path


class SchemaExportTest(unittest.TestCase):
    def test_schema_is_current(self):
        backend = Path(__file__).resolve().parents[1]
        result = subprocess.run(
            [sys.executable, "-m", "scripts.generate_schema", "--check"],
            cwd=backend, capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
