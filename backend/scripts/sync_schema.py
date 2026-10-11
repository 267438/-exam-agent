"""
SQLite 轻量 schema 对齐脚本。

背景：项目没有引入 Alembic，`create_all()` 只建**缺失的表**、
不会给已存在的表补**缺失的列**。历史数据库文件因此会与 ORM 定义漂移，
典型表现：`sqlite3.OperationalError: table wrong_questions has no column named correct_method`。

本脚本用 `ALTER TABLE ... ADD COLUMN` 幂等地补齐缺失列。

用法（在 backend/ 目录下执行）：
    python -m scripts.sync_schema            # 检查并补齐
    python -m scripts.sync_schema --dry-run  # 只报告差异，不修改

限制：仅支持补列。列的删除、类型变更、约束变更需要手工处理或引入 Alembic。
"""

from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("APP_ENV", "production")

from sqlalchemy import inspect, text  # noqa: E402

from app.core.database import Base, engine  # noqa: E402
import app.models  # noqa: F401,E402  注册所有模型


def _sql_type(column) -> str:
    """把 SQLAlchemy 列类型编译为 SQLite 可用的类型名。"""
    try:
        return column.type.compile(dialect=engine.dialect)
    except Exception:  # noqa: BLE001
        return "TEXT"


def _default_clause(column) -> str:
    """
    生成 ADD COLUMN 的默认值子句。

    SQLite 的 ADD COLUMN 若声明 NOT NULL 必须给默认值；
    这里对"可空或有默认值"的列给出安全默认，其余返回空字符串。
    """
    if column.default is not None and getattr(column.default, "arg", None) is not None:
        arg = column.default.arg
        if callable(arg):
            return ""
        if isinstance(arg, bool):
            return " DEFAULT 0" if not arg else " DEFAULT 1"
        if isinstance(arg, (int, float)):
            return f" DEFAULT {arg}"
        if isinstance(arg, str):
            escaped = arg.replace("'", "''")
            return f" DEFAULT '{escaped}'"
    if not column.nullable:
        return " DEFAULT NULL"
    return ""


def find_missing() -> dict[str, list[str]]:
    """返回 {表名: [缺失列名]}。"""
    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())
    missing: dict[str, list[str]] = {}

    for table in Base.metadata.sorted_tables:
        if table.name not in existing_tables:
            continue  # 缺失的表交给 create_all()
        db_columns = {c["name"] for c in inspector.get_columns(table.name)}
        absent = [c.name for c in table.columns if c.name not in db_columns]
        if absent:
            missing[table.name] = absent
    return missing


def main() -> int:
    from app.core.database import engine
    from app.core.sqlite_maintenance import require_sqlite

    require_sqlite(engine)
    parser = argparse.ArgumentParser(description="补齐 SQLite 缺失列")
    parser.add_argument("--dry-run", action="store_true", help="只报告差异，不修改")
    args = parser.parse_args()

    print(f"数据库：{engine.url}")
    Base.metadata.create_all(bind=engine)  # 先补齐缺失的表

    missing = find_missing()
    if not missing:
        print("[OK] schema 已与 ORM 定义一致，无需变更。")
        return 0

    print("发现缺失列：")
    for table, columns in missing.items():
        print(f"  - {table}: {', '.join(columns)}")

    if args.dry_run:
        print("[DRY-RUN] 未修改数据库。")
        return 0

    applied = 0
    with engine.begin() as conn:
        for table, columns in missing.items():
            model = Base.metadata.tables[table]
            for name in columns:
                column = model.columns[name]
                ddl = (
                    f'ALTER TABLE "{table}" ADD COLUMN "{name}" '
                    f"{_sql_type(column)}{_default_clause(column)}"
                )
                conn.execute(text(ddl))
                print(f"  + {ddl}")
                applied += 1

    print(f"[OK] 已补齐 {applied} 个列。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
