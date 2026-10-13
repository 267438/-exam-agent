"""Synthetic historical SQLite + real, uniquely named temporary PostgreSQL.

No real source, application configuration, application engine or LLM is used.
Run from backend: ../.venv/Scripts/python.exe tests/test_postgresql_migration.py
"""
from datetime import datetime
from contextlib import contextmanager, closing
import json
import os
import re
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import Boolean, DateTime, Float, Integer, JSON, String, create_engine, event, text
from sqlalchemy.dialects.sqlite import dialect as sqlite_dialect

from scripts import postgresql_migration as migration
from scripts.migrate_sqlite_to_postgres import run_cli
from tests.postgresql_fixture import temporary_postgresql, upgrade


@contextmanager
def writable_source(path):
    with closing(sqlite3.connect(path)) as connection, connection:
        yield connection


def make_row(table_name, **overrides):
    """Raw SQLite values, with every mapped field explicitly populated."""
    table = migration.Base.metadata.tables[table_name]
    row = {}
    for col in table.c:
        if col.nullable:
            value = None
        elif isinstance(col.type, JSON):
            value = "{}"
        elif isinstance(col.type, Boolean):
            value = 0
        elif isinstance(col.type, Integer):
            value = 10
        elif isinstance(col.type, Float):
            value = 1.0
        elif isinstance(col.type, DateTime):
            value = "2026-10-11 09:00:00.123456"
        elif isinstance(col.type, String):
            value = "synthetic"
        else:
            raise AssertionError("Unhandled fixture type")
        row[col.name] = value
    if "user_id" in row:
        row["user_id"] = "fixture-owner"
    if "owner_user_id" in row:
        row["owner_user_id"] = "__public__"
    if "course_id" in row:
        row["course_id"] = 10
    if table_name == "users":
        row["id"] = "fixture-owner"
    if "status" in row:
        row["status"] = "ready"
    row.update(overrides)
    return row


def synthetic_rows():
    rows = {table.name: [make_row(table.name)] for table in migration.TABLES}
    rows["users"].append(make_row("users", id="fixture-other"))
    rows["ai_learning_chunk"] = [
        make_row("ai_learning_chunk", id=31, anchor="sql-null", embedding=None),
        make_row("ai_learning_chunk", id=32, anchor="json-null", embedding="null"),
        make_row("ai_learning_chunk", id=33, anchor="json-object", embedding="{}"),
        make_row("ai_learning_chunk", id=34, anchor="json-list", embedding="[]"),
    ]
    rows["ai_learning_review"][0]["chunk_id"] = 31
    rows["ai_learning_progress"][0]["practice_evidence"] = None
    rows["custom_course"][0]["outline_ai_review"] = None
    rows["custom_course_lesson"][0].update(ai_review=None, quiz_spares=None)
    rows["exam_task"][0]["plan_id"] = 10
    rows["exam_attempt"][0].update(task_id=10, wrong_question_id=10)
    return rows


def create_source(path, rows=None, *, legacy=True):
    """Permissive SQLite schema reproduces historic nullability and drift.

    Public test fixture also used by downstream migration HTTP acceptance tests.
    All values are invented; never pass data from a real source to test output.
    """
    rows = synthetic_rows() if rows is None else rows
    with writable_source(path) as connection:
        for table in migration.TABLES:
            fields = [col for col in table.c if not (legacy and (table.name, col.name) in migration.MISSING_DEFAULTS)]
            columns = ', '.join('"' + col.name + '" ' + str(col.type.compile(dialect=sqlite_dialect())) for col in fields)
            connection.execute(f'CREATE TABLE "{table.name}" ({columns})')
            for row in rows.get(table.name, []):
                names = [col.name for col in fields]
                connection.execute(f'INSERT INTO "{table.name}" (' + ','.join('"' + name + '"' for name in names) + ') VALUES (' + ','.join('?' for _ in names) + ')', [row[name] for name in names])
    return Path(path)


class PostgreSQLMigrationTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.source = create_source(Path(self.folder.name) / "source.db")
        self.fixture = temporary_postgresql()
        self.engine = self.fixture.__enter__()
        self.addCleanup(self.fixture.__exit__, None, None, None)
        upgrade(self.engine)

    def reject(self, code, *, source=None):
        with self.assertRaises(migration.MigrationError) as caught:
            migration.preflight(source or self.source, self.engine)
        self.assertEqual(caught.exception.code, code)

    def sequence_state(self):
        result = {}
        with self.engine.connect() as connection:
            for name, in connection.execute(text("SELECT sequencename FROM pg_sequences WHERE schemaname='public'")):
                result[name] = tuple(connection.execute(text(f'SELECT last_value, is_called FROM public."{name}"')).one())
        return result

    def empty(self):
        with self.engine.connect() as connection:
            return all(connection.scalar(text(f'SELECT count(*) FROM "{table.name}"')) == 0 for table in migration.TABLES)

    def test_pure_import_and_dry_run_are_readonly(self):
        result = subprocess.run([sys.executable, "-c", "import sys; import scripts.postgresql_migration; assert not {'app.core.database', 'app.core.config', 'app.main'} & set(sys.modules)"], capture_output=True)
        self.assertEqual(result.returncode, 0)
        before, sequences = migration.file_sha256(self.source), self.sequence_state()
        statements = []
        def capture(conn, cursor, statement, parameters, context, executemany):
            statements.append(statement.upper())
        event.listen(self.engine, "before_cursor_execute", capture)
        try:
            report = migration.preflight(self.source, self.engine)
        finally:
            event.remove(self.engine, "before_cursor_execute", capture)
        self.assertTrue(self.empty())
        self.assertEqual(sequences, self.sequence_state())
        self.assertEqual(before, migration.file_sha256(self.source))
        self.assertTrue(any("SET TRANSACTION READ ONLY" in statement for statement in statements))
        self.assertFalse(any(re.match(r"\s*(INSERT|UPDATE|DELETE|ALTER|CREATE|DROP|TRUNCATE)\b", statement) or "NEXTVAL(" in statement for statement in statements))
        self.assertEqual(sum(count for key, count in report["conversions"].items() if key.startswith("missing_default:")), 7)
        self.assertEqual(sum(count for key, count in report["conversions"].items() if key.startswith("null_default:")), 3)

    def test_execute_preserves_all_fields_json_states_and_primary_keys(self):
        before = migration.file_sha256(self.source)
        report = migration.migrate(self.source, self.engine, dry_run=False)
        verified = migration.verify(self.source, self.engine, baseline_report=report)
        self.assertEqual(report["tables"], verified["tables"])
        self.assertEqual(before, migration.file_sha256(self.source))
        with self.engine.connect() as connection:
            states = connection.execute(text("SELECT id, embedding::text FROM ai_learning_chunk ORDER BY id")).all()
            self.assertEqual(states, [(31, None), (32, "null"), (33, "{}"), (34, "[]")])
            self.assertIsNone(connection.scalar(text("SELECT practice_evidence::text FROM ai_learning_progress")))
            self.assertEqual(connection.scalar(text("SELECT outline_ai_review::text FROM custom_course")), "{}")
            self.assertEqual(connection.execute(text("SELECT ai_review::text,quiz_spares::text FROM custom_course_lesson")).one(), ("{}", "[]"))
            self.assertEqual(connection.scalar(text("SELECT generation_version FROM custom_course")), 0)
            self.assertIsNone(connection.scalar(text("SELECT execution_token FROM custom_course")))
        self.reject("TARGET_NOT_EMPTY")

    def test_all_sequences_nonempty_and_empty_allow_normal_insert(self):
        # One empty integer table; rest retain integer ids. Check ordinary INSERT
        # RETURNING id, not nextval, so column overflow/collision is exercised.
        rows = synthetic_rows()
        rows["user_profiles"] = []
        self.source.unlink()
        create_source(self.source, rows)
        migration.migrate(self.source, self.engine, dry_run=False)
        with self.engine.begin() as connection:
            for table in migration.TABLES:
                if len(table.primary_key.columns) != 1 or not isinstance(next(iter(table.primary_key)).type, Integer):
                    continue
                row = make_row(table.name)
                row.pop("id")
                for col in table.c:
                    if isinstance(col.type, JSON) and row[col.name] is not None:
                        row[col.name] = json.loads(row[col.name])
                    elif isinstance(col.type, Boolean) and row[col.name] is not None:
                        row[col.name] = bool(row[col.name])
                    elif isinstance(col.type, DateTime) and row[col.name] is not None:
                        row[col.name] = datetime.fromisoformat(row[col.name])
                # Vary every unique key without breaking FK/user ownership.
                for name in ("anchor", "confirm_key", "task_key", "submission_id", "question_id"):
                    if name in row:
                        row[name] = "normal-insert"
                if "day" in row:
                    row["day"] = 99
                if table.name == "ai_learning_seed":
                    row["course_slug"] = "normal-insert"
                if table.name == "ai_learning_review":
                    row["chunk_id"] = 34
                if table.name == "exam_attempt":
                    row["task_id"] = 10
                if table.name == "theater_event":
                    row["client_request_id"] = "normal-insert"
                    row["seq"] = 11
                inserted = connection.scalar(table.insert().values(**row).returning(table.c.id))
                previous = max((item["id"] for item in rows[table.name]), default=0)
                self.assertEqual(inserted, max(1, previous + 1))

    def test_mid_import_and_mid_sequence_failure_roll_back_everything(self):
        for fail_at in ("INSERT INTO custom_course_lesson", "ALTER SEQUENCE public.custom_course_lesson"):
            with self.subTest(fail_at=fail_at):
                states = self.sequence_state()
                def fail(conn, cursor, statement, parameters, context, executemany):
                    if statement.startswith(fail_at):
                        raise RuntimeError("synthetic failure")
                event.listen(self.engine, "before_cursor_execute", fail)
                try:
                    with self.assertRaises(RuntimeError):
                        migration.migrate(self.source, self.engine, dry_run=False)
                finally:
                    event.remove(self.engine, "before_cursor_execute", fail)
                self.assertTrue(self.empty())
                self.assertEqual(states, self.sequence_state())

    def test_invalid_values_fail_before_writes(self):
        cases = [
            ("ai_learning_chunk", "tags", '{"x":1,"x":2}', "INVALID_VALUE"),
            ("ai_learning_chunk", "tags", "[NaN]", "INVALID_VALUE"),
            ("ai_learning_chunk", "tags", "[Infinity]", "INVALID_VALUE"),
            ("ai_learning_chunk", "tags", "[1e999]", "INVALID_VALUE"),
            ("ai_learning_chunk", "tags", "{", "INVALID_VALUE"),
            ("ai_learning_chunk", "tags", '["\\u0000"]', "INVALID_VALUE"),
            ("ai_learning_chunk", "title", "x" * 301, "STRING_TOO_LONG"),
            ("ai_learning_chunk", "is_weak", 2, "INVALID_VALUE"),
            ("ai_learning_chunk", "day", 2147483648, "INVALID_VALUE"),
            ("ai_learning_chunk", "id", 2147483647, "SEQUENCE_EXHAUSTED"),
            ("ai_learning_chunk", "day", "bad", "INVALID_VALUE"),
            ("ai_learning_chunk", "content", None, "NULL_NOT_ALLOWED"),
            ("ai_learning_chunk", "created_at", "2026-10-11", "INVALID_VALUE"),
            ("ai_learning_chunk", "created_at", "2026-02-30 01:00:00", "INVALID_VALUE"),
            ("custom_course", "status", "generating", "ACTIVE_GENERATION"),
            ("ai_learning_review", "chunk_id", 999, "ORPHAN_FOREIGN_KEY"),
            ("custom_course_lesson", "user_id", "fixture-other", "COURSE_OWNER"),
            ("ai_learning_progress", "user_id", "absent", "UNKNOWN_USER"),
            ("exam_task", "plan_id", 999, "LOGICAL_OWNER_REFERENCE"),
            ("exam_attempt", "wrong_question_id", 999, "LOGICAL_OWNER_REFERENCE"),
            ("custom_course", "outline", None, "NULL_NOT_ALLOWED"),
        ]
        for table, field, value, code in cases:
            with self.subTest(table=table, field=field, code=code):
                candidate = Path(self.folder.name) / "invalid.db"
                candidate.unlink(missing_ok=True)
                rows = synthetic_rows()
                rows[table][0][field] = value
                create_source(candidate, rows)
                self.reject(code, source=candidate)
                self.assertTrue(self.empty())

    def test_unique_primary_and_partial_keys_rejected(self):
        for table in ("users", "ai_learning_progress", "ai_learning_chunk", "exam_plan"):
            with self.subTest(table=table):
                rows = synthetic_rows()
                duplicate = rows[table][0].copy()
                if table != "users":
                    duplicate["id"] = 99
                if table == "exam_plan":
                    rows[table][0]["status"] = duplicate["status"] = "active"
                    duplicate["confirm_key"] = "other"
                rows[table].append(duplicate)
                candidate = Path(self.folder.name) / "duplicate.db"
                candidate.unlink(missing_ok=True)
                create_source(candidate, rows)
                self.reject("DUPLICATE_KEY", source=candidate)

    def test_schema_head_missing_columns_predicate_and_constraint_drift(self):
        with self.engine.begin() as connection:
            connection.execute(text("UPDATE alembic_version SET version_num='wrong'"))
        self.reject("SCHEMA_HEAD")
        with self.engine.begin() as connection:
            connection.execute(text("UPDATE alembic_version SET version_num=:head"), {"head": migration.HEAD})
            connection.execute(text("ALTER TABLE users ALTER COLUMN display_name TYPE varchar(49)"))
        self.reject("SCHEMA_DRIFT")
        with self.engine.begin() as connection:
            connection.execute(text("ALTER TABLE users ALTER COLUMN display_name TYPE varchar(50)"))
            connection.execute(text("DROP INDEX uq_chunk_public_slug_day_anchor"))
            connection.execute(text("CREATE UNIQUE INDEX uq_chunk_public_slug_day_anchor ON ai_learning_chunk(course_slug,day,anchor) WHERE owner_user_id='__pub lic__'"))
        self.reject("SCHEMA_INDEX_PREDICATE")

    def test_source_schema_and_nonempty_wal_refuse(self):
        with writable_source(self.source) as connection:
            connection.execute("ALTER TABLE users ADD COLUMN unknown TEXT")
        self.reject("UNKNOWN_SOURCE_COLUMN")
        self.source.unlink()
        create_source(self.source)
        with writable_source(self.source) as connection:
            connection.execute("ALTER TABLE users DROP COLUMN display_name")
        self.reject("MISSING_SOURCE_COLUMN")
        self.source.unlink()
        create_source(self.source)
        wal = Path(str(self.source) + "-wal")
        wal.write_bytes(b"synthetic wal")
        self.reject("SOURCE_NOT_SNAPSHOT")

    def test_verifier_readonly_and_source_target_baseline_tamper(self):
        report = migration.migrate(self.source, self.engine, dry_run=False)
        state = self.sequence_state()
        with mock.patch.object(migration, "_target_rows", wraps=migration._target_rows) as read:
            migration.verify(self.source, self.engine, baseline_report=report)
            conn = read.call_args.args[0]
            self.assertTrue(conn.closed)
        self.assertEqual(state, self.sequence_state())
        bad = dict(report, tables={})
        with self.assertRaises(migration.MigrationError) as error:
            migration.verify(self.source, self.engine, baseline_report=bad)
        self.assertEqual(error.exception.code, "BASELINE_TAMPERED")
        with self.engine.begin() as connection:
            connection.execute(text("UPDATE ai_learning_chunk SET embedding='null'::json WHERE id=31"))
        with self.assertRaises(migration.MigrationError) as error:
            migration.verify(self.source, self.engine)
        self.assertEqual(error.exception.code, "VERIFY_DIGEST_MISMATCH")
        with writable_source(self.source) as connection:
            connection.execute("UPDATE users SET display_name='changed'")
        with self.assertRaises(migration.MigrationError) as error:
            migration.verify(self.source, self.engine, baseline_report=report)
        self.assertEqual(error.exception.code, "BASELINE_SOURCE_CHANGED")

    def test_utc_normalization_and_source_hash_change_rolls_back(self):
        with writable_source(self.source) as connection:
            connection.execute("UPDATE users SET created_at='2026-10-11T09:00:00+08:00'")
        report = migration.preflight(self.source, self.engine)
        self.assertEqual(report["conversions"]["utc_normalized:users.created_at"], 2)
        with mock.patch.object(migration, "_code_version", return_value={"test": True}), mock.patch.object(migration, "file_sha256", side_effect=["before", "after"]):
            with self.assertRaises(migration.MigrationError) as error:
                migration.migrate(self.source, self.engine, dry_run=False)
        self.assertEqual(error.exception.code, "SOURCE_CHANGED")
        self.assertTrue(self.empty())

    def test_wrong_target_refused_without_creating_sqlite_file(self):
        target = Path(self.folder.name) / "not-postgresql.db"
        engine = create_engine("sqlite:///" + target.as_posix())
        self.addCleanup(engine.dispose)
        for function in (migration.preflight, migration.migrate, migration.verify):
            with self.assertRaises(migration.MigrationError) as error:
                function(self.source, engine)
            self.assertEqual(error.exception.code, "TARGET_NOT_POSTGRESQL")
        self.assertFalse(target.exists())
        report = Path(self.folder.name) / "wrong-target-report.json"
        with mock.patch.dict(os.environ, {"S": str(self.source), "T": "sqlite:///" + target.as_posix(), "R": str(report)}), mock.patch("builtins.print"):
            code = run_cli(argv=["--source-env", "S", "--target-env", "T", "--report-env", "R", "--dry-run"])
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(report.read_text())["code"], "TARGET_NOT_POSTGRESQL")
        self.assertFalse(target.exists())

    def test_missing_head_fk_and_sequence_default_fail_closed(self):
        with self.engine.begin() as connection:
            connection.execute(text("DELETE FROM alembic_version"))
        self.reject("SCHEMA_HEAD")
        with self.engine.begin() as connection:
            connection.execute(text("INSERT INTO alembic_version(version_num) VALUES(:head)"), {"head": migration.HEAD})
            connection.execute(text("ALTER TABLE ai_learning_chunk ALTER COLUMN id DROP DEFAULT"))
        self.reject("SCHEMA_SEQUENCE_DEFAULT")
        with self.engine.begin() as connection:
            connection.execute(text("ALTER TABLE ai_learning_chunk ALTER COLUMN id SET DEFAULT nextval('ai_learning_chunk_id_seq'::regclass)"))
            connection.execute(text("ALTER SEQUENCE ai_learning_chunk_id_seq INCREMENT BY 2"))
        self.reject("SCHEMA_SEQUENCE_DEFINITION")
        with self.engine.begin() as connection:
            connection.execute(text("ALTER SEQUENCE ai_learning_chunk_id_seq INCREMENT BY 1"))
            from sqlalchemy import inspect
            name = inspect(connection).get_foreign_keys("ai_learning_review")[0]["name"]
            connection.execute(text('ALTER TABLE ai_learning_review DROP CONSTRAINT "' + name + '"'))
        self.reject("SCHEMA_DRIFT")

    def test_non_primary_server_default_changes_and_removals_are_rejected(self):
        # A normal HEAD must pass before each single-default mutation. These
        # columns cannot be repaired silently by explicit import field values.
        migration.preflight(self.source, self.engine)
        with self.engine.begin() as connection:
            connection.execute(text("ALTER TABLE custom_course ALTER COLUMN generation_version SET DEFAULT 99"))
        self.reject("SCHEMA_DRIFT")
        with self.engine.begin() as connection:
            connection.execute(text("ALTER TABLE custom_course ALTER COLUMN generation_version SET DEFAULT 0"))
        migration.preflight(self.source, self.engine)
        with self.engine.begin() as connection:
            connection.execute(text("ALTER TABLE users ALTER COLUMN created_at DROP DEFAULT"))
        self.reject("SCHEMA_DRIFT")
        self.assertTrue(self.empty())

    def test_volatile_default_is_never_evaluated_in_any_operation(self):
        source_hash = migration.file_sha256(self.source)
        # Empty target: dry-run and execute must fail before evaluating nextval.
        with self.engine.begin() as connection:
            connection.execute(text("ALTER TABLE custom_course ALTER COLUMN generation_version SET DEFAULT nextval('ai_learning_chunk_id_seq'::regclass)"))
        before = self.sequence_state()
        for function in (migration.preflight, lambda source, engine: migration.migrate(source, engine, dry_run=False), migration.verify):
            with self.assertRaises(migration.MigrationError) as error:
                function(self.source, self.engine)
            self.assertEqual(error.exception.code, "SCHEMA_DRIFT")
            self.assertEqual(before, self.sequence_state())
            self.assertTrue(self.empty())
            self.assertEqual(source_hash, migration.file_sha256(self.source))
        # A migrated target must equally refuse a volatile default in verifier.
        with self.engine.begin() as connection:
            connection.execute(text("ALTER TABLE custom_course ALTER COLUMN generation_version SET DEFAULT 0"))
        migration.migrate(self.source, self.engine, dry_run=False)
        with self.engine.begin() as connection:
            connection.execute(text("ALTER TABLE custom_course ALTER COLUMN generation_version SET DEFAULT nextval('ai_learning_chunk_id_seq'::regclass)"))
        before = self.sequence_state()
        with self.assertRaises(migration.MigrationError) as error:
            migration.verify(self.source, self.engine)
        self.assertEqual(error.exception.code, "SCHEMA_DRIFT")
        self.assertEqual(before, self.sequence_state())

    def test_json_number_precision_loss_rejected_without_source_or_target_changes(self):
        for index, token in enumerate(("1e-400", "9007199254740993.0", "1.0000000000000001", "-1e-400")):
            with self.subTest(case=index):
                rows = synthetic_rows()
                rows["ai_learning_chunk"][0]["tags"] = "[" + token + "]"
                candidate = create_source(Path(self.folder.name) / f"precision-{index}.db", rows)
                before, state = migration.file_sha256(candidate), self.sequence_state()
                for function in (migration.preflight, lambda source, engine: migration.migrate(source, engine, dry_run=False)):
                    with self.assertRaises(migration.MigrationError) as error:
                        function(candidate, self.engine)
                    self.assertEqual(error.exception.code, "INVALID_VALUE")
                    self.assertEqual(error.exception.table, "ai_learning_chunk")
                    self.assertEqual(error.exception.field, "tags")
                    self.assertTrue(self.empty())
                    self.assertEqual(before, migration.file_sha256(candidate))
                    self.assertEqual(state, self.sequence_state())
        rows = synthetic_rows()
        rows["ai_learning_chunk"][0]["tags"] = "[0.1,1.0,1e+20]"
        accepted = create_source(Path(self.folder.name) / "precision-safe.db", rows)
        report = migration.migrate(accepted, self.engine, dry_run=False)
        self.assertEqual(report["tables"], migration.verify(accepted, self.engine)["tables"])

    def test_logical_cross_user_owners_and_private_partial_index(self):
        cases = [
            ("exam_plan", "user_id", "fixture-other", "LOGICAL_OWNER_REFERENCE"),
            ("exam_task", "user_id", "fixture-other", "LOGICAL_OWNER_REFERENCE"),
            ("wrong_questions", "user_id", "fixture-other", "LOGICAL_OWNER_REFERENCE"),
            ("ai_learning_chunk", "owner_user_id", "fixture-other", "CHUNK_OWNER"),
            ("users", "id", "__public__", "RESERVED_USER_ID"),
        ]
        for index, (table, field, value, code) in enumerate(cases):
            rows = synthetic_rows()
            rows[table][0][field] = value
            candidate = create_source(Path(self.folder.name) / f"owner-{index}.db", rows)
            self.reject(code, source=candidate)
        rows = synthetic_rows()
        rows["ai_learning_chunk"][0]["owner_user_id"] = "fixture-owner"
        duplicate = dict(rows["ai_learning_chunk"][0], id=99)
        rows["ai_learning_chunk"].append(duplicate)
        candidate = create_source(Path(self.folder.name) / "private-duplicate.db", rows)
        self.reject("DUPLICATE_KEY", source=candidate)

    def test_source_snapshot_does_not_create_sidecars_and_is_query_only(self):
        before = migration.file_sha256(self.source)
        with migration.source_snapshot(self.source) as (connection, digest):
            self.assertEqual(digest, before)
            self.assertEqual(connection.execute("PRAGMA query_only").fetchone()[0], 1)
            self.assertTrue(connection.in_transaction)
            with self.assertRaises(sqlite3.OperationalError):
                connection.execute("DELETE FROM users")
        self.assertEqual(before, migration.file_sha256(self.source))
        self.assertFalse(Path(str(self.source) + "-wal").exists())
        self.assertFalse(Path(str(self.source) + "-shm").exists())

    def test_verifier_enforces_postgresql_readonly_transaction(self):
        migration.migrate(self.source, self.engine, dry_run=False)
        original = migration._target_rows
        def check_readonly(connection):
            self.assertEqual(connection.scalar(text("SHOW transaction_read_only")), "on")
            self.assertEqual(connection.scalar(text("SHOW transaction_isolation")), "repeatable read")
            return original(connection)
        with mock.patch.object(migration, "_target_rows", side_effect=check_readonly):
            migration.verify(self.source, self.engine)

    def test_verifier_rejects_sequence_restarted_to_existing_id(self):
        migration.migrate(self.source, self.engine, dry_run=False)
        with self.engine.begin() as connection:
            connection.execute(text("ALTER SEQUENCE ai_learning_chunk_id_seq RESTART WITH 31"))
        before = self.sequence_state()
        with self.assertRaises(migration.MigrationError) as error:
            migration.verify(self.source, self.engine)
        self.assertEqual(error.exception.code, "SEQUENCE_NOT_READY")
        self.assertEqual(before, self.sequence_state())

    def test_safe_cli_reports_and_explicit_environment_only(self):
        report_path = Path(self.folder.name) / "report.json"
        environment = {"SYNTHETIC_SOURCE": str(self.source),
                       "SYNTHETIC_TARGET": self.engine.url.render_as_string(hide_password=False),
                       "SYNTHETIC_REPORT": str(report_path)}
        args = ["--source-env", "SYNTHETIC_SOURCE", "--target-env", "SYNTHETIC_TARGET", "--report-env", "SYNTHETIC_REPORT", "--dry-run"]
        with mock.patch.dict(os.environ, environment), mock.patch("builtins.print"):
            self.assertEqual(run_cli(argv=args), 0)
        report = report_path.read_text()
        for private in ("fixture-owner", "synthetic", "password_hash\": \"synthetic", self.engine.url.password or "never-secret"):
            self.assertNotIn(private, report)
        with mock.patch.dict(os.environ, {"SYNTHETIC_REPORT": str(self.source)}), mock.patch("builtins.print"):
            before = migration.file_sha256(self.source)
            self.assertEqual(run_cli(argv=args), 1)
            self.assertEqual(before, migration.file_sha256(self.source))
        with mock.patch.dict(os.environ, {"SYNTHETIC_SOURCE": str(self.source), "SYNTHETIC_REPORT": str(report_path)}), mock.patch("builtins.print"):
            self.assertEqual(run_cli(argv=args), 1)
        self.assertEqual(json.loads(report_path.read_text())["code"], "ENV_REQUIRED")

    def test_cli_subprocess_roundtrip_and_baseline(self):
        imported = Path(self.folder.name) / "imported.json"
        verified = Path(self.folder.name) / "verified.json"
        environment = dict(os.environ, SYN_SOURCE=str(self.source),
                           SYN_TARGET=self.engine.url.render_as_string(hide_password=False),
                           SYN_IMPORT=str(imported), SYN_VERIFY=str(verified))
        base = ["--source-env", "SYN_SOURCE", "--target-env", "SYN_TARGET"]
        first = subprocess.run([sys.executable, "-m", "scripts.migrate_sqlite_to_postgres", *base,
                                "--report-env", "SYN_IMPORT", "--execute"], env=environment, capture_output=True)
        self.assertEqual(first.returncode, 0, first.stdout.decode(errors="replace"))
        second = subprocess.run([sys.executable, "-m", "scripts.verify_postgres_migration", *base,
                                 "--report-env", "SYN_VERIFY", "--baseline-report-env", "SYN_IMPORT"], env=environment, capture_output=True)
        self.assertEqual(second.returncode, 0, second.stdout.decode(errors="replace"))
        self.assertEqual(json.loads(imported.read_text())["tables"], json.loads(verified.read_text())["tables"])
        repeated = subprocess.run([sys.executable, "-m", "scripts.migrate_sqlite_to_postgres", *base,
                                   "--report-env", "SYN_IMPORT", "--execute"], env=environment, capture_output=True)
        self.assertEqual(repeated.returncode, 1)
        self.assertEqual(json.loads(imported.read_text())["code"], "TARGET_NOT_EMPTY")
        for output in (first.stdout, second.stdout, repeated.stdout, first.stderr, second.stderr, repeated.stderr):
            self.assertNotIn(b"fixture-owner", output)
            self.assertNotIn((self.engine.url.password or "never-secret").encode(), output)

    def test_cli_rejects_report_hardlink_and_unwritable_report_before_import(self):
        linked = Path(self.folder.name) / "linked.json"
        os.link(self.source, linked)
        environment = {"S": str(self.source), "T": self.engine.url.render_as_string(hide_password=False), "R": str(linked)}
        args = ["--source-env", "S", "--target-env", "T", "--report-env", "R", "--execute"]
        before = migration.file_sha256(self.source)
        with mock.patch.dict(os.environ, environment), mock.patch("builtins.print"):
            self.assertEqual(run_cli(argv=args), 1)
        self.assertEqual(before, migration.file_sha256(self.source))
        self.assertTrue(self.empty())
        environment["R"] = str(Path(self.folder.name) / "missing-parent" / "report.json")
        with mock.patch.dict(os.environ, environment), mock.patch("builtins.print"):
            self.assertEqual(run_cli(argv=args), 1)
        self.assertTrue(self.empty())


if __name__ == "__main__":
    unittest.main(verbosity=2)
