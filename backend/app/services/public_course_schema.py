"""既定公开课 schema 对齐：补列、回填 slug、换唯一键、建播种表。

sync_schema 只补列。部分唯一索引与 UNIQUE 约束变更必须走本模块。
幂等：可在 ingest / 启动时调用。检测到 ``*_old`` 残留则拒绝执行。
"""

from __future__ import annotations

import logging

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

from app.core.model_base import Base
from app.models.ai_learning import DEFAULT_COURSE_SLUG, PUBLIC_OWNER

logger = logging.getLogger(__name__)

NEW_PUBLIC_INDEX = "uq_chunk_public_slug_day_anchor"
NEW_OWNER_INDEX = "uq_chunk_owner_slug_day_anchor"
OLD_PUBLIC_INDEX = "uq_chunk_public_day_anchor"
OLD_OWNER_INDEX = "uq_chunk_owner_day_anchor"


def _has_column(engine: Engine, table: str, column: str) -> bool:
    inspector = inspect(engine)
    if table not in inspector.get_table_names():
        return False
    return column in {c["name"] for c in inspector.get_columns(table)}


def _index_names(engine: Engine, table: str) -> set[str]:
    inspector = inspect(engine)
    if table not in inspector.get_table_names():
        return set()
    return {i["name"] for i in inspector.get_indexes(table) if i.get("name")}


def _table_sql(conn, table: str) -> str:
    row = conn.execute(
        text("SELECT sql FROM sqlite_master WHERE type='table' AND name=:n"),
        {"n": table},
    ).fetchone()
    return (row[0] or "") if row else ""


def _add_slug_column(conn, table: str) -> None:
    conn.execute(
        text(
            f"ALTER TABLE {table} ADD COLUMN course_slug VARCHAR(80) "
            f"DEFAULT '{DEFAULT_COURSE_SLUG}'"
        )
    )


def _backfill_slug(conn, table: str) -> None:
    conn.execute(
        text(
            f"UPDATE {table} SET course_slug = :slug "
            "WHERE course_slug IS NULL OR course_slug = ''"
        ),
        {"slug": DEFAULT_COURSE_SLUG},
    )


def _rebuild_unique_table(
    conn,
    table: str,
    create_sql: str,
    copy_sql: str,
) -> None:
    old = f"{table}_old"
    names = {
        r[0]
        for r in conn.execute(text("SELECT name FROM sqlite_master WHERE type='table'")).fetchall()
    }
    if old in names:
        raise RuntimeError(
            f"检测到残留的 {old}，说明上次重建中途失败。请先人工把数据搬回 {table}。"
        )
    conn.execute(text("PRAGMA foreign_keys=off"))
    conn.execute(text(f"ALTER TABLE {table} RENAME TO {old}"))
    conn.execute(text(create_sql))
    conn.execute(text(copy_sql))
    count_new = conn.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar()
    count_old = conn.execute(text(f"SELECT COUNT(*) FROM {old}")).scalar()
    if count_new != count_old:
        raise RuntimeError(
            f"{table} 重建行数不一致：new={count_new} old={count_old}，已中止删旧表"
        )
    conn.execute(text(f"DROP TABLE {old}"))
    conn.execute(text("PRAGMA foreign_keys=on"))


def ensure_public_course_schema(engine: Engine) -> None:
    """幂等：补 course_slug、换唯一键、建目录/播种表、回填 agent-learning。"""
    if engine.dialect.name == "postgresql":
        from app.core.schema_version import validate_schema_version

        validate_schema_version(engine)
        return
    if engine.dialect.name != "sqlite":
        raise RuntimeError("public_course_schema only supports SQLite; PostgreSQL uses Alembic")
    Base.metadata.create_all(bind=engine)

    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    for leftover in (
        "ai_learning_chunk_old",
        "ai_learning_progress_old",
        "ai_learning_generated_day_old",
    ):
        if leftover in tables:
            raise RuntimeError(
                f"检测到残留的 {leftover}，请先人工收口后再跑公开课 schema 对齐。"
            )

    with engine.begin() as conn:
        for table in ("ai_learning_chunk", "ai_learning_progress", "ai_learning_generated_day"):
            if table not in tables:
                continue
            if not _has_column(engine, table, "course_slug"):
                _add_slug_column(conn, table)
            _backfill_slug(conn, table)

        if "ai_learning_chunk" in tables:
            conn.execute(text(f"DROP INDEX IF EXISTS {OLD_PUBLIC_INDEX}"))
            conn.execute(text(f"DROP INDEX IF EXISTS {OLD_OWNER_INDEX}"))
            conn.execute(
                text(
                    f"CREATE UNIQUE INDEX IF NOT EXISTS {NEW_PUBLIC_INDEX} "
                    f"ON ai_learning_chunk (course_slug, day, anchor) "
                    f"WHERE owner_user_id = '{PUBLIC_OWNER}'"
                )
            )
            conn.execute(
                text(
                    f"CREATE UNIQUE INDEX IF NOT EXISTS {NEW_OWNER_INDEX} "
                    f"ON ai_learning_chunk (owner_user_id, course_slug, day, anchor) "
                    f"WHERE owner_user_id <> '{PUBLIC_OWNER}'"
                )
            )

        if "ai_learning_progress" in tables:
            sql = _table_sql(conn, "ai_learning_progress")
            if "uq_ai_learning_progress_user_day" in sql:
                # 旧表级 UNIQUE(user_id, day) 仍在，必须整表重建
                cols = [c["name"] for c in inspect(engine).get_columns("ai_learning_progress")]
                col_list = ", ".join(cols)
                create_sql = """
                CREATE TABLE ai_learning_progress (
                    id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT,
                    user_id VARCHAR(50),
                    course_slug VARCHAR(80) NOT NULL DEFAULT 'agent-learning',
                    day INTEGER NOT NULL,
                    study_date VARCHAR(10),
                    topic VARCHAR(400),
                    mastery_status VARCHAR(50),
                    interval_note TEXT,
                    learned_points JSON,
                    pending_route JSON,
                    weak_points JSON,
                    quiz_score FLOAT,
                    quiz_total INTEGER,
                    quiz_taken BOOLEAN,
                    source_file VARCHAR(120),
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    CONSTRAINT uq_ai_learning_progress_user_slug_day
                        UNIQUE (user_id, course_slug, day)
                )
                """
                _rebuild_unique_table(
                    conn,
                    "ai_learning_progress",
                    create_sql,
                    f"INSERT INTO ai_learning_progress ({col_list}) SELECT {col_list} FROM ai_learning_progress_old",
                )

        if "ai_learning_generated_day" in tables:
            sql = _table_sql(conn, "ai_learning_generated_day")
            if "uq_ai_learning_generated_day_user_day" in sql:
                create_sql = """
                CREATE TABLE ai_learning_generated_day (
                    id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT,
                    user_id VARCHAR(50) NOT NULL,
                    course_slug VARCHAR(80) NOT NULL DEFAULT 'agent-learning',
                    day INTEGER NOT NULL,
                    status VARCHAR(20) NOT NULL,
                    topic VARCHAR(400) NOT NULL DEFAULT '',
                    stage VARCHAR(100) NOT NULL DEFAULT '',
                    difficulty VARCHAR(20) NOT NULL DEFAULT '',
                    content_json JSON NOT NULL,
                    quiz JSON NOT NULL,
                    raw_llm_output TEXT NOT NULL DEFAULT '',
                    error_message TEXT NOT NULL DEFAULT '',
                    generating_started_at DATETIME,
                    reviewed_at DATETIME,
                    ai_review JSON NOT NULL,
                    ai_reviewed_at DATETIME,
                    ai_review_model VARCHAR(100) NOT NULL DEFAULT '',
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                    CONSTRAINT uq_ai_learning_generated_day_user_slug_day
                        UNIQUE (user_id, course_slug, day)
                )
                """
                _rebuild_unique_table(
                    conn,
                    "ai_learning_generated_day",
                    create_sql,
                    """
                    INSERT INTO ai_learning_generated_day (
                        id, user_id, course_slug, day, status, topic, stage, difficulty,
                        content_json, quiz, raw_llm_output, error_message,
                        generating_started_at, reviewed_at, ai_review, ai_reviewed_at,
                        ai_review_model, created_at, updated_at
                    )
                    SELECT
                        id, user_id, COALESCE(NULLIF(course_slug, ''), 'agent-learning'),
                        day, status, topic, stage, difficulty,
                        COALESCE(content_json, '{}'), COALESCE(quiz, '[]'),
                        COALESCE(raw_llm_output, ''), COALESCE(error_message, ''),
                        generating_started_at, reviewed_at,
                        COALESCE(ai_review, '{}'), ai_reviewed_at,
                        COALESCE(ai_review_model, ''), created_at, updated_at
                    FROM ai_learning_generated_day_old
                    """,
                )

        if "users" in tables and "ai_learning_seed" in set(
            inspect(engine).get_table_names()
        ):
            conn.execute(
                text(
                    """
                    INSERT INTO ai_learning_seed (user_id, course_slug, seeded_at)
                    SELECT id, :slug, seeded_at FROM users
                    WHERE seeded_at IS NOT NULL
                      AND NOT EXISTS (
                        SELECT 1 FROM ai_learning_seed s
                        WHERE s.user_id = users.id AND s.course_slug = :slug
                      )
                    """
                ),
                {"slug": DEFAULT_COURSE_SLUG},
            )

    logger.info("公开课 schema 已对齐（course_slug / 按课唯一键 / 播种表）")
