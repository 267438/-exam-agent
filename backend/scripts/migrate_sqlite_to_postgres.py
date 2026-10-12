"""Explicit environment-only CLI; never load application .env/configuration."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import tempfile

from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.pool import NullPool

from scripts.postgresql_migration import MigrationError, _strict_json, migrate, verify


def _environment(name):
    value = os.environ.get(name)
    if not value:
        raise MigrationError("ENV_REQUIRED")
    return value


def run_cli(*, verifier=False, argv=None):
    parser = argparse.ArgumentParser(description="Offline SQLite snapshot / PostgreSQL migration audit")
    parser.add_argument("--source-env", required=True)
    parser.add_argument("--target-env", required=True)
    parser.add_argument("--report-env", required=True)
    if verifier:
        parser.add_argument("--baseline-report-env")
    else:
        action = parser.add_mutually_exclusive_group(required=True)
        action.add_argument("--dry-run", action="store_true")
        action.add_argument("--execute", action="store_true")
    args = parser.parse_args(argv)
    report_path, report_temporary, engine = None, None, None
    try:
        source = Path(_environment(args.source_env)).resolve()
        candidate = Path(_environment(args.report_env)).resolve()
        protected = {source, *(Path(str(source) + suffix) for suffix in ("-wal", "-shm", "-journal"))}
        if candidate in protected or (candidate.exists() and source.exists() and candidate.samefile(source)):
            raise MigrationError("REPORT_OVERWRITES_SOURCE")
        if candidate.exists() and not candidate.is_file():
            raise MigrationError("REPORT_NOT_FILE")
        # Check report storage before any execute transaction; use atomic replace
        # so an output hard link can never truncate a source or a baseline file.
        report_path = candidate
        descriptor, filename = tempfile.mkstemp(prefix=".migration-report-", suffix=".tmp", dir=report_path.parent)
        os.close(descriptor)
        report_temporary = Path(filename)
        baseline = None
        if verifier and args.baseline_report_env:
            baseline_path = Path(_environment(args.baseline_report_env)).resolve()
            if candidate == baseline_path or (candidate.exists() and baseline_path.exists() and candidate.samefile(baseline_path)):
                report_path = None
                raise MigrationError("REPORT_OVERWRITES_BASELINE")
            baseline = _strict_json(baseline_path.read_text(encoding="utf-8"))
        url = make_url(_environment(args.target_env))
        if url.get_backend_name() != "postgresql":
            raise MigrationError("TARGET_NOT_POSTGRESQL")
        engine = create_engine(url.set(drivername="postgresql+psycopg"),
                               poolclass=NullPool, hide_parameters=True,
                               connect_args={"connect_timeout": 10, "options": "-c timezone=UTC"})
        report = verify(source, engine, baseline_report=baseline) if verifier else migrate(source, engine, dry_run=args.dry_run)
    except MigrationError as error:
        report = error.report()
    except Exception:
        # Driver errors include private parameters and URLs; never stringify them.
        report = MigrationError("MIGRATION_OPERATION_FAILED").report()
    finally:
        if engine is not None:
            engine.dispose()
    if report_path is not None and report_temporary is not None:
        try:
            report_temporary.write_text(json.dumps(report, ensure_ascii=True, sort_keys=True, indent=2) + "\n", encoding="utf-8")
            os.replace(report_temporary, report_path)
        except OSError:
            report = MigrationError("REPORT_WRITE_FAILED").report()
    if report_temporary is not None:
        try:
            report_temporary.unlink(missing_ok=True)
        except OSError:
            report = MigrationError("REPORT_WRITE_FAILED").report()
    print(json.dumps({key: report[key] for key in ("status", "exit_code", "code", "table", "field") if key in report}))
    return report["exit_code"]


def main():
    return run_cli()


if __name__ == "__main__":
    raise SystemExit(main())
