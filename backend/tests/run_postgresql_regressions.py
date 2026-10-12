"""Run isolated PostgreSQL regressions in fresh processes, fail on any error.

Run after the frontend production build when including the HTTP/BFF regression.
No existing services or application database are used.
"""
from pathlib import Path
import os
import subprocess
import sys
import time

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

FIRST = ["test_postgresql_schema.py", "test_postgresql_migration.py",
         "test_postgresql_migrated_http.py", "test_postgresql_concurrency.py",
         "test_postgresql_request_transactions.py"]
BUSINESS = ["test_" + name + ".py" for name in (
    "public_course_slug", "user_isolation", "generated_day_isolation",
    "generated_day_flow", "custom_course_isolation", "custom_course_recall",
    "usage_service", "today_service", "async_generation", "exam_learning",
    "custom_course_personalization", "custom_course_progression", "generation_orphan",
    "generation_review", "generation_revision", "pregen_on_pass", "lesson_service",
    "quiz_progression", "learning_quality", "postgresql_fixture_validation",
)]


def main():
    from tests.postgresql_fixture import bootstrap_url
    bootstrap_url()  # Missing bootstrap is an error, never a skipped acceptance.
    if os.environ.get("TEST_DATABASE_MODE", "postgresql") != "postgresql":
        raise RuntimeError("PostgreSQL acceptance cannot use SQLite compatibility mode")
    files = {path.name: path for path in (BACKEND / "tests").glob("test_*.py")}
    required = FIRST + BUSINESS + ["test_postgresql_bff.py"]
    missing = [name for name in required if name not in files]
    if missing:
        raise RuntimeError("Missing required regressions: " + ", ".join(missing))
    order = FIRST + sorted(set(files) - set(FIRST) - {"test_postgresql_bff.py"}) + ["test_postgresql_bff.py"]
    env = os.environ.copy()
    env.update(TEST_DATABASE_MODE="postgresql", PYTHONIOENCODING="utf-8")
    start = time.perf_counter()
    for name in order:
        print("\n==> " + name, flush=True)
        result = subprocess.run([sys.executable, str(files[name])], cwd=BACKEND, env=env)
        if result.returncode:
            print(f"FAILED: {name} (exit {result.returncode})", flush=True)
            return result.returncode
    print(f"PostgreSQL quality gate: {len(order)} scripts exit 0; {time.perf_counter() - start:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
