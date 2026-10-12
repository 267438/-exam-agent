"""Pure bootstrap validation: never fall back to a production database."""
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests.postgresql_fixture import bootstrap_url


class BootstrapValidationTests(unittest.TestCase):
    def test_missing_test_url_rejects_production_fallback(self):
        with patch.dict(os.environ, {"DATABASE_URL": "postgresql://production/real"}, clear=True), \
                patch("tests.postgresql_fixture.dotenv_values", return_value={}):
            with self.assertRaisesRegex(RuntimeError, "no production URL fallback"):
                bootstrap_url()

    def test_bootstrap_requires_postgresql(self):
        with patch.dict(os.environ, {"TEST_DATABASE_URL": "sqlite:///:memory:"}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "must use PostgreSQL"):
                bootstrap_url()

    def test_explicit_bootstrap_normalizes_driver(self):
        with patch.dict(os.environ, {"TEST_DATABASE_URL": "postgresql://test_admin:synthetic@localhost/postgres"}, clear=True):
            url = bootstrap_url()
            self.assertEqual(url.drivername, "postgresql+psycopg")
            self.assertEqual(url.database, "postgres")
            self.assertEqual(url.username, "test_admin")


class CleanupExitTests(unittest.TestCase):
    """No DB: inject failures in fresh processes to exercise actual exit codes."""

    def run_fixture_process(self, code):
        prefix = ('import os\nos.environ["TEST_DATABASE_MODE"] = "postgresql"\n'
                  'from tests import business_fixture as fixture\n')
        result = subprocess.run([sys.executable, "-c", prefix + code],
                                cwd=Path(__file__).resolve().parents[1],
                                capture_output=True, text=True, timeout=20)
        self.assertNotIn("private-cleanup-password", result.stdout + result.stderr)
        self.assertNotIn("postgresql://", result.stdout + result.stderr)
        return result

    def test_normal_cleanup_keeps_exit_zero(self):
        result = self.run_fixture_process('fixture._stack.callback(print, "cleaned", flush=True)\nprint("body passed", flush=True)')
        self.assertEqual(result.returncode, 0)
        self.assertIn("body passed", result.stdout)
        self.assertIn("cleaned", result.stdout)
        self.assertEqual(result.stderr, "")

    def test_resource_cleanup_failure_fails_process_and_attempts_all_resources(self):
        result = self.run_fixture_process('''
fixture._stack.callback(print, "first resource cleaned", flush=True)
def fail():
    raise RuntimeError("postgresql://admin:private-cleanup-password@localhost/private")
fixture._stack.callback(fail)
fixture._stack.callback(print, "last resource cleaned", flush=True)
print("body passed", flush=True)
''')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("body passed", result.stdout)
        self.assertIn("first resource cleaned", result.stdout)
        self.assertIn("last resource cleaned", result.stdout)
        self.assertEqual(result.stderr, "Isolated regression cleanup failed\n")

    def test_dispose_failure_still_closes_stack_and_fails_process(self):
        result = self.run_fixture_process('''
import sys
from types import SimpleNamespace
def fail():
    raise RuntimeError("private-cleanup-password")
sys.modules["app.core.database"] = SimpleNamespace(engine=SimpleNamespace(dispose=fail))
fixture._stack.callback(print, "resource cleaned after dispose failure", flush=True)
''')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("resource cleaned after dispose failure", result.stdout)
        self.assertEqual(result.stderr, "Isolated regression cleanup failed\n")

    def test_partial_setup_cleanup_failure_is_nonzero_without_private_diagnostics(self):
        result = self.run_fixture_process('''
from contextlib import contextmanager
from unittest.mock import patch
@contextmanager
def temporary_database():
    try:
        yield object()
    finally:
        print("partial setup resource cleaned", flush=True)
        raise RuntimeError("private-cleanup-password")
with patch.object(fixture, "temporary_postgresql", temporary_database), \\
     patch.object(fixture, "upgrade", side_effect=RuntimeError("setup failed")):
    fixture.configure_database()
''')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("partial setup resource cleaned", result.stdout)
        self.assertIn("Isolated regression cleanup failed", result.stderr)

    def test_caught_setup_error_cannot_hide_cleanup_failure(self):
        result = self.run_fixture_process('''
from contextlib import contextmanager
from unittest.mock import patch
@contextmanager
def temporary_database():
    try:
        yield object()
    finally:
        raise RuntimeError("private-cleanup-password")
with patch.object(fixture, "temporary_postgresql", temporary_database), \\
     patch.object(fixture, "upgrade", side_effect=RuntimeError("setup failed")):
    try:
        fixture.configure_database()
    except RuntimeError:
        print("body caught setup error", flush=True)
''')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("body caught setup error", result.stdout)
        self.assertEqual(result.stderr, "Isolated regression cleanup failed\n")


if __name__ == "__main__":
    unittest.main(verbosity=2)
