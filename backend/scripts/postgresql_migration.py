"""Offline, fail-closed SQLite snapshot -> PostgreSQL Core migration.

No application engine/config/services are imported. Public entry points return
aggregate reports only; SourceData is internal and must never be printed.
"""
from __future__ import annotations

from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, DecimalException
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import subprocess

from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import (BigInteger, Boolean, DateTime, Float, Integer, JSON,
                        MetaData, SmallInteger, String, Text, UniqueConstraint,
                        cast, func, inspect, select, text)

from app.core.model_base import Base
import app.models  # noqa: F401: pure metadata registration only

HEAD = "20261012_0001"
TABLES = tuple(Base.metadata.sorted_tables)
MISSING_DEFAULTS = {
    **{(table, field): value
       for table in ("ai_learning_generated_day", "custom_course", "custom_course_lesson")
       for field, value in (("generation_version", 0), ("execution_token", None))},
    ("llm_usage_event", "call_id"): None,
}
NULL_DEFAULTS = {
    ("custom_course", "outline_ai_review"): {},
    ("custom_course_lesson", "ai_review"): {},
    ("custom_course_lesson", "quiz_spares"): [],
}
DATETIME_RE = re.compile(r"\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})?\Z")


class MigrationError(Exception):
    """Safe diagnostics: never include values, SQL, URLs or driver exceptions."""

    def __init__(self, code: str, table: str | None = None, field: str | None = None):
        self.code, self.table, self.field = code, table, field
        super().__init__(" / ".join(value for value in (code, table, field) if value))

    def report(self):
        return {"status": "failed", "exit_code": 1, "code": self.code,
                "table": self.table, "field": self.field}


@dataclass(frozen=True)
class JsonValue:
    value: object


@dataclass
class SourceData:
    rows: dict
    sha256: str
    conversions: dict


def file_sha256(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _no_journal(path):
    for suffix in ("-wal", "-journal"):
        companion = Path(str(path) + suffix)
        if companion.exists() and companion.stat().st_size:
            raise MigrationError("SOURCE_NOT_SNAPSHOT")


@contextmanager
def source_snapshot(source):
    path = Path(source).resolve(strict=True)
    if not path.is_file():
        raise MigrationError("SOURCE_NOT_FILE")
    _no_journal(path)
    before = file_sha256(path)
    # immutable also prevents SQLite from creating WAL/SHM sidecars while opening
    # a WAL-mode *snapshot*. Nonempty journals are rejected before opening.
    connection = sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)
    try:
        connection.execute("PRAGMA query_only = ON")
        connection.execute("BEGIN")
        if connection.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise MigrationError("SOURCE_INTEGRITY")
        if connection.execute("PRAGMA foreign_key_check").fetchone():
            raise MigrationError("SOURCE_FOREIGN_KEY")
        yield connection, before
        _no_journal(path)
        if before != file_sha256(path):
            raise MigrationError("SOURCE_CHANGED")
    finally:
        connection.rollback()
        connection.close()


def _strict_json(raw):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("duplicate")
            result[key] = value
        return result

    def reject_constant(_):
        raise ValueError("nonfinite")

    def finite_float(value):
        parsed = float(value)
        if not math.isfinite(parsed):
            raise ValueError("nonfinite")
        try:
            if Decimal(value) != Decimal(str(parsed)):
                raise ValueError("precision_loss")
        except DecimalException:
            raise ValueError("precision_loss") from None
        return parsed

    parsed = json.loads(raw, object_pairs_hook=pairs, parse_constant=reject_constant,
                        parse_float=finite_float)
    # PostgreSQL's UTF8 JSON parser cannot represent NUL or unpaired surrogates.
    def strings(value):
        if isinstance(value, str):
            if "\x00" in value:
                raise ValueError("nul")
            value.encode("utf-8", errors="strict")
        elif isinstance(value, dict):
            for key, item in value.items():
                strings(key)
                strings(item)
        elif isinstance(value, list):
            for item in value:
                strings(item)
    strings(parsed)
    return parsed


def _convert(column, value, counts):
    table, field = column.table.name, column.name
    key = (table, field)
    if value is None and key in NULL_DEFAULTS:
        counts[f"null_default:{table}.{field}"] += 1
        return JsonValue(NULL_DEFAULTS[key])
    if value is None:
        if not column.nullable:
            raise MigrationError("NULL_NOT_ALLOWED", table, field)
        return None
    kind = column.type
    try:
        if isinstance(kind, JSON):
            if not isinstance(value, str):
                raise ValueError("type")
            return JsonValue(_strict_json(value))
        if isinstance(kind, Boolean):
            if type(value) is not int or value not in (0, 1):
                raise ValueError("boolean")
            return bool(value)
        if isinstance(kind, Integer):
            bits = 64 if isinstance(kind, BigInteger) else 16 if isinstance(kind, SmallInteger) else 32
            if type(value) is not int or not -(2 ** (bits - 1)) <= value < 2 ** (bits - 1):
                raise ValueError("integer")
            if column.primary_key and value == 2 ** (bits - 1) - 1:
                raise MigrationError("SEQUENCE_EXHAUSTED", table, field)
            return value
        if isinstance(kind, Float):
            if type(value) not in (int, float) or not math.isfinite(value):
                raise ValueError("float")
            return float(value)
        if isinstance(kind, DateTime):
            if not isinstance(value, str) or not DATETIME_RE.fullmatch(value):
                raise ValueError("datetime")
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if parsed.tzinfo is not None:
                parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
                counts[f"utc_normalized:{table}.{field}"] += 1
            return parsed
        if isinstance(kind, String):
            if not isinstance(value, str) or "\x00" in value:
                raise ValueError("string")
            value.encode("utf-8", errors="strict")
            if kind.length and len(value) > kind.length:
                raise MigrationError("STRING_TOO_LONG", table, field)
            return value
        raise MigrationError("UNSUPPORTED_TYPE", table, field)
    except (ValueError, TypeError, OverflowError, RecursionError):
        raise MigrationError("INVALID_VALUE", table, field) from None


def _read_source(connection, sha256):
    tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
              if not row[0].startswith("sqlite_")}
    if tables != {table.name for table in TABLES}:
        raise MigrationError("SOURCE_TABLE_SET")
    rows, counts = {}, Counter()
    for table in TABLES:
        columns = {row[1] for row in connection.execute(f'PRAGMA table_info("{table.name}")')}
        expected = set(table.c.keys())
        if columns - expected:
            raise MigrationError("UNKNOWN_SOURCE_COLUMN", table.name)
        for name in expected - columns:
            if (table.name, name) not in MISSING_DEFAULTS:
                raise MigrationError("MISSING_SOURCE_COLUMN", table.name, name)
        selected = [column.name for column in table.c if column.name in columns]
        sql = ', '.join('"' + name + '"' for name in selected)
        converted = []
        for raw in connection.execute(f'SELECT {sql} FROM "{table.name}"'):
            source_row = dict(zip(selected, raw))
            row = {}
            for column in table.c:
                if column.name in source_row:
                    value = source_row[column.name]
                else:
                    value = MISSING_DEFAULTS[(table.name, column.name)]
                    counts[f"missing_default:{table.name}.{column.name}"] += 1
                row[column.name] = _convert(column, value, counts)
            converted.append(row)
        rows[table.name] = converted
    _validate_relations(rows)
    return SourceData(rows, sha256, dict(sorted(counts.items())))


def _index_applies(index, row):
    if index.name == "uq_chunk_public_slug_day_anchor":
        return row["owner_user_id"] == "__public__"
    if index.name == "uq_chunk_owner_slug_day_anchor":
        return row["owner_user_id"] != "__public__"
    if index.name == "uq_exam_active_plan":
        return row["status"] == "active"
    if index.name == "uq_theater_active_case":
        return row["status"] == "active"
    if index.dialect_options["postgresql"].get("where") is not None:
        raise MigrationError("UNKNOWN_PARTIAL_INDEX", index.table.name)
    return True


def _validate_relations(rows):
    users = {row["id"] for row in rows["users"]}
    if "__public__" in users:
        raise MigrationError("RESERVED_USER_ID", "users", "id")
    for table in TABLES:
        unique_sets = [(list(table.primary_key.columns), lambda row: True)]
        unique_sets += [(list(item.columns), lambda row: True) for item in table.constraints
                        if isinstance(item, UniqueConstraint)]
        unique_sets += [(list(item.columns), lambda row, idx=item: _index_applies(idx, row))
                        for item in table.indexes if item.unique]
        for columns, applies in unique_sets:
            seen = set()
            for row in rows[table.name]:
                key = tuple(row[col.name] for col in columns)
                if not applies(row) or any(value is None for value in key):
                    continue
                if key in seen:
                    raise MigrationError("DUPLICATE_KEY", table.name, ",".join(col.name for col in columns))
                seen.add(key)
        for row in rows[table.name]:
            for owner in ("user_id", "owner_user_id"):
                if owner in row and row[owner] not in users:
                    if not (table.name == "ai_learning_chunk" and row[owner] == "__public__"):
                        raise MigrationError("UNKNOWN_USER", table.name, owner)
            for constraint in table.foreign_key_constraints:
                targets = constraint.elements
                values = tuple(row[fk.parent.name] for fk in targets)
                if any(value is None for value in values):
                    continue
                target_table = targets[0].column.table.name
                if not any(tuple(candidate[fk.column.name] for fk in targets) == values
                           for candidate in rows[target_table]):
                    raise MigrationError("ORPHAN_FOREIGN_KEY", table.name)
            if "course_id" in row:
                course = next((item for item in rows["custom_course"] if item["id"] == row["course_id"]), None)
                if course is None or course["user_id"] != row["user_id"]:
                    raise MigrationError("COURSE_OWNER", table.name, "course_id")
            if table.name == "ai_learning_review":
                chunk = next(item for item in rows["ai_learning_chunk"] if item["id"] == row["chunk_id"])
                if chunk["owner_user_id"] not in ("__public__", row["user_id"]):
                    raise MigrationError("CHUNK_OWNER", table.name, "chunk_id")
            links = {"exam_task": (("plan_id", "exam_plan"),),
                     "exam_attempt": (("task_id", "exam_task"), ("wrong_question_id", "wrong_questions")),
                     "theater_event": (("run_id", "theater_run"),)}
            for field, target in links.get(table.name, ()):
                if row[field] is not None:
                    related = next((item for item in rows[target] if item["id"] == row[field]), None)
                    if related is None or related["user_id"] != row["user_id"]:
                        raise MigrationError("LOGICAL_OWNER_REFERENCE", table.name, field)
            if table.name in ("ai_learning_generated_day", "custom_course", "custom_course_lesson") and row["status"] == "generating":
                raise MigrationError("ACTIVE_GENERATION", table.name, "status")


def _predicate(value):
    # Normalize PostgreSQL's deparser syntax *outside* quoted literals only.
    # Removing whitespace/case inside '__public__' could accept a different key.
    parts = re.split(r"('(?:''|[^'])*')", "" if value is None else str(value))
    return ''.join(part if index % 2 else re.sub(r"[\s()]|::(?:text|character varying)", "", part).replace("!=", "<>")
                   for index, part in enumerate(parts))


def _compare_default_statically(context, inspected_column, metadata_column,
                               inspected_default, metadata_default, rendered_metadata_default):
    """Return a definite bool: never fall back to Alembic's SELECT evaluation.

    This immutable schema has only zero and transaction timestamps as non-PK
    defaults. Serial PK expressions and sequence ownership are checked separately.
    Unknown expressions are drift even if evaluating them might produce a match.
    """
    if metadata_column.primary_key and isinstance(metadata_column.type, Integer):
        return False
    if metadata_column.server_default is None:
        return inspected_default is not None
    expected = str(metadata_column.server_default.arg).strip().lower()
    actual = (inspected_default or "").strip().lower()
    if expected == "0":
        return actual not in {"0", "'0'::integer", "(0)", "('0'::integer)"}
    if expected == "now()":
        return actual not in {"now()", "current_timestamp", "(now())", "(current_timestamp)"}
    return True


def validate_target(connection, *, require_empty):
    if connection.dialect.name != "postgresql":
        raise MigrationError("TARGET_NOT_POSTGRESQL")
    inspector = inspect(connection)
    if set(inspector.get_table_names(schema="public")) != {t.name for t in TABLES} | {"alembic_version"}:
        raise MigrationError("TARGET_TABLE_SET")
    if connection.execute(text("SELECT version_num FROM public.alembic_version")).scalars().all() != [HEAD]:
        raise MigrationError("SCHEMA_HEAD")
    # Alembic compares column types/nullability/defaults, unique constraints and indexes.
    if compare_metadata(MigrationContext.configure(connection, opts={"compare_type": True,
                                                                    "compare_server_default": _compare_default_statically}), Base.metadata):
        raise MigrationError("SCHEMA_DRIFT")
    for table in TABLES:
        reflected_columns = {column["name"]: column for column in inspector.get_columns(table.name, schema="public")}
        if inspector.get_pk_constraint(table.name, schema="public")["constrained_columns"] != list(table.primary_key.columns.keys()):
            raise MigrationError("SCHEMA_PRIMARY_KEY", table.name)
        expected_fk = {(tuple(fk.parent.name for fk in constraint.elements),
                        constraint.elements[0].column.table.name,
                        tuple(fk.column.name for fk in constraint.elements))
                       for constraint in table.foreign_key_constraints}
        actual_fk = {(tuple(fk["constrained_columns"]), fk["referred_table"], tuple(fk["referred_columns"]))
                     for fk in inspector.get_foreign_keys(table.name, schema="public")}
        if actual_fk != expected_fk:
            raise MigrationError("SCHEMA_FOREIGN_KEY", table.name)
        indexes = {idx["name"]: idx for idx in inspector.get_indexes(table.name, schema="public")}
        for index in table.indexes:
            actual = indexes.get(index.name)
            if actual is None or _predicate(actual.get("dialect_options", {}).get("postgresql_where")) != _predicate(index.dialect_options["postgresql"].get("where")):
                raise MigrationError("SCHEMA_INDEX_PREDICATE", table.name)
        for column in table.primary_key:
            if isinstance(column.type, Integer):
                sequence = connection.scalar(text("SELECT pg_get_serial_sequence(:table, :field)"),
                                             {"table": "public." + table.name, "field": column.name})
                if not sequence:
                    raise MigrationError("SCHEMA_SEQUENCE", table.name, column.name)
                expression = reflected_columns[column.name].get("default") or ""
                match = re.fullmatch(r"nextval\('([^']+)'::regclass\)", expression)
                if match is None or connection.scalar(text("SELECT to_regclass(:actual) = to_regclass(:expected)"),
                                                      {"actual": match.group(1), "expected": sequence}) is not True:
                    raise MigrationError("SCHEMA_SEQUENCE_DEFAULT", table.name, column.name)
                sequence_definition = connection.execute(text("SELECT seqincrement, seqmin, seqmax, seqcycle FROM pg_sequence WHERE seqrelid=to_regclass(:sequence)"), {"sequence": sequence}).one()
                bits = 64 if isinstance(column.type, BigInteger) else 16 if isinstance(column.type, SmallInteger) else 32
                if tuple(sequence_definition) != (1, 1, 2 ** (bits - 1) - 1, False):
                    raise MigrationError("SCHEMA_SEQUENCE_DEFINITION", table.name, column.name)
        if require_empty and connection.scalar(select(func.count()).select_from(table)):
            raise MigrationError("TARGET_NOT_EMPTY", table.name)
    # Unvalidated FK constraints / invalid indexes must not pass metadata reflection.
    if connection.scalar(text("SELECT count(*) FROM pg_constraint c JOIN pg_namespace n ON n.oid=c.connamespace WHERE n.nspname='public' AND NOT c.convalidated")):
        raise MigrationError("SCHEMA_UNVALIDATED_CONSTRAINT")
    if connection.scalar(text("SELECT count(*) FROM pg_index i JOIN pg_class t ON t.oid=i.indrelid JOIN pg_namespace n ON n.oid=t.relnamespace WHERE n.nspname='public' AND (NOT i.indisvalid OR NOT i.indisready)")):
        raise MigrationError("SCHEMA_INVALID_INDEX")


def _canonical(value):
    if value is None:
        return ["sql_null"]
    if isinstance(value, JsonValue):
        return ["json", value.value]
    if isinstance(value, datetime):
        return ["datetime", value.isoformat(timespec="microseconds")]
    return [type(value).__name__, value]


def _encoded(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True, allow_nan=False,
                      separators=(",", ":")).encode("ascii")


def summarize(rows):
    result = {}
    for table in TABLES:
        ordered = sorted(rows[table.name], key=lambda row: tuple(row[col.name] for col in table.primary_key))
        fields = {col.name: hashlib.sha256(_encoded([_canonical(row[col.name]) for row in ordered])).hexdigest()
                  for col in table.c}
        result[table.name] = {"row_count": len(ordered), "fields_sha256": fields,
                              "sha256": hashlib.sha256(_encoded(fields)).hexdigest()}
    return result


def _code_version():
    root = Path(__file__).resolve().parents[2]
    def git(*args):
        return subprocess.run(["git", *args], cwd=root, check=True,
                              capture_output=True).stdout
    try:
        head = git("rev-parse", "HEAD").decode("ascii").strip()
        diff = git("diff", "--binary", "HEAD")
        untracked = git("ls-files", "--others", "--exclude-standard", "-z").split(b"\0")
        digest = hashlib.sha256(diff)
        for name in sorted(item for item in untracked if item):
            path = root / os.fsdecode(name)
            if path.is_file():
                digest.update(name)
                digest.update(file_sha256(path).encode("ascii"))
        return {"git_head": head, "dirty": bool(diff or any(untracked)),
                "dirty_sha256": digest.hexdigest(),
                "untracked_file_count": sum(bool(item) for item in untracked)}
    except (OSError, subprocess.SubprocessError):
        raise MigrationError("CODE_VERSION_UNAVAILABLE") from None


def _report(data, operation):
    return {"format_version": 1, "status": "ok", "exit_code": 0,
            "operation": operation, "source_sha256": data.sha256,
            "schema_head": HEAD, "code_version": _code_version(),
            "tables": summarize(data.rows), "conversions": data.conversions,
            "checks": {"orphans": 0, "duplicates": 0, "active_generations": 0,
                       "sequences_checked": 0 if operation == "dry_run" else sum(isinstance(col.type, Integer) for table in TABLES for col in table.primary_key)}}


def _target_rows(connection):
    rows = {}
    for table in TABLES:
        fields = [cast(col, Text).label(col.name) if isinstance(col.type, JSON) else col for col in table.c]
        converted = []
        for raw in connection.execute(select(*fields)).mappings():
            row = dict(raw)
            for col in table.c:
                if isinstance(col.type, JSON) and row[col.name] is not None:
                    row[col.name] = JsonValue(_strict_json(row[col.name]))
            converted.append(row)
        rows[table.name] = converted
    return rows


def _validate_sequence_readiness(connection, rows):
    """Inspect sequence state without nextval or other database writes."""
    for table in TABLES:
        for column in table.primary_key:
            if not isinstance(column.type, Integer):
                continue
            sequence = connection.scalar(text("SELECT pg_get_serial_sequence(:table, :field)"),
                                         {"table": "public." + table.name, "field": column.name})
            quoted = '.'.join(connection.dialect.identifier_preparer.quote(part) for part in sequence.split('.'))
            last_value, is_called = connection.execute(text(f"SELECT last_value, is_called FROM {quoted}")).one()
            next_value = last_value + 1 if is_called else last_value
            maximum = max((row[column.name] for row in rows[table.name]), default=0)
            bits = 64 if isinstance(column.type, BigInteger) else 16 if isinstance(column.type, SmallInteger) else 32
            if not max(1, maximum + 1) <= next_value < 2 ** (bits - 1):
                raise MigrationError("SEQUENCE_NOT_READY", table.name, column.name)


def preflight(source, engine):
    return migrate(source, engine, dry_run=True)


def migrate(source, engine, *, dry_run=True):
    if engine.dialect.name != "postgresql":
        raise MigrationError("TARGET_NOT_POSTGRESQL")
    with source_snapshot(source) as (sqlite, sha256):
        data = _read_source(sqlite, sha256)
        report = _report(data, "dry_run" if dry_run else "execute")
        with engine.connect() as connection, connection.begin():
            if dry_run:
                connection.execute(text("SET TRANSACTION READ ONLY"))
            connection.execute(text("SET LOCAL search_path TO public"))
            validate_target(connection, require_empty=True)
            if not dry_run:
                # One transaction, fixed metadata identifiers; block concurrent DML/DDL
                # and recheck emptiness after acquiring every business table lock.
                names = ', '.join('public."' + table.name + '"' for table in TABLES)
                connection.execute(text("SET LOCAL lock_timeout = '10s'"))
                connection.execute(text(f"LOCK TABLE {names} IN ACCESS EXCLUSIVE MODE"))
                validate_target(connection, require_empty=True)
                metadata = MetaData()
                for original in TABLES:
                    target = original.to_metadata(metadata)
                    for col in target.c:
                        if isinstance(col.type, JSON):
                            col.type = JSON(none_as_null=True)
                    values = [{key: (JSON.NULL if value.value is None else value.value)
                               if isinstance(value, JsonValue) else value
                               for key, value in row.items()} for row in data.rows[original.name]]
                    if values:
                        connection.execute(target.insert(), values)
                target_summary = summarize(_target_rows(connection))
                if target_summary != report["tables"]:
                    raise MigrationError("IMPORT_DIGEST_MISMATCH")
                for table in TABLES:
                    for column in table.primary_key:
                        if not isinstance(column.type, Integer):
                            continue
                        sequence = connection.scalar(text("SELECT pg_get_serial_sequence(:table, :field)"),
                                                     {"table": "public." + table.name, "field": column.name})
                        # RESTART is transactional, unlike setval; empty tables start at 1.
                        maximum = max((row[column.name] for row in data.rows[table.name]), default=0)
                        next_value = max(1, maximum + 1)
                        quoted = '.'.join(connection.dialect.identifier_preparer.quote(part) for part in sequence.split('.'))
                        connection.execute(text(f"ALTER SEQUENCE {quoted} RESTART WITH {next_value}"))
                _validate_sequence_readiness(connection, data.rows)
            _no_journal(Path(source).resolve())
            if file_sha256(source) != sha256:
                raise MigrationError("SOURCE_CHANGED")
        return report


def verify(source, engine, *, baseline_report=None):
    if engine.dialect.name != "postgresql":
        raise MigrationError("TARGET_NOT_POSTGRESQL")
    with source_snapshot(source) as (sqlite, sha256):
        data = _read_source(sqlite, sha256)
        report = _report(data, "verify")
        if baseline_report is not None:
            if not isinstance(baseline_report, dict) or baseline_report.get("status") != "ok" or baseline_report.get("exit_code") != 0 or baseline_report.get("format_version") != 1:
                raise MigrationError("BASELINE_TAMPERED")
            if baseline_report.get("source_sha256") != sha256:
                raise MigrationError("BASELINE_SOURCE_CHANGED")
            for field in ("schema_head", "tables", "conversions"):
                if baseline_report.get(field) != report[field]:
                    raise MigrationError("BASELINE_TAMPERED")
        with engine.connect() as connection, connection.begin():
            connection.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"))
            connection.execute(text("SET LOCAL search_path TO public"))
            validate_target(connection, require_empty=False)
            rows = _target_rows(connection)
            actual = summarize(rows)
            if actual != report["tables"]:
                mismatch = next(table.name for table in TABLES if actual[table.name] != report["tables"][table.name])
                raise MigrationError("VERIFY_DIGEST_MISMATCH", mismatch)
            _validate_sequence_readiness(connection, rows)
        return report
