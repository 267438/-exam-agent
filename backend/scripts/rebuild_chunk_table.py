"""
ai_learning_chunk 表重建脚本（CHG-010 / 方案 §5.2、决策 B）

背景
----
本项目没有迁移工具，`scripts/sync_schema.py` 只能**补列**，
其自述限制为「列的删除、类型变更、**约束变更需要手工处理**或引入 Alembic」。

本次需要给 `ai_learning_chunk` 增加 `owner_user_id` / `origin` 两列，
并把唯一约束从 `uq(day, anchor)` 换成两条**部分唯一索引**：

    -- 公共课程卡：同一 (day, anchor) 只有一行
    CREATE UNIQUE INDEX uq_chunk_public_day_anchor
        ON ai_learning_chunk (day, anchor) WHERE owner_user_id = '__public__';
    -- 每个用户私有资料：同一 (owner, day, anchor) 只有一行
    CREATE UNIQUE INDEX uq_chunk_owner_day_anchor
        ON ai_learning_chunk (owner_user_id, day, anchor) WHERE owner_user_id <> '__public__';

为什么不用 NULL 表示公共卡（★ 关键）
------------------------------------
SQLite 的 UNIQUE 约束把 NULL 视为**互不相同**，因此多行
`(NULL, day, anchor)` 可以同时存在——唯一约束对公共卡完全失效，
ingest 的幂等依据会被绕过，公共课程卡重复入库。
因此公共卡使用哨兵值 `PUBLIC_OWNER = '__public__'`（NOT NULL）。

执行流程（SQLite 官方推荐的表重建）
-----------------------------------
1. 备份数据库文件
2. 关闭外键 → 重命名旧表 → 按新 ORM 定义重建 → 拷贝数据（显式保留 id）
   → 删除旧表 → 重建两条部分唯一索引 → 提交 → 恢复外键
3. 校验：孤儿 review 行数为 0、索引存在、owner 全部为 __public__

★ 数据拷贝显式保留 `id`，因此 `ai_learning_review.chunk_id` 的引用关系不受影响。

用法（在 backend/ 目录下执行）
------------------------------
    python -m scripts.rebuild_chunk_table --dry-run   # 只报告，不修改
    python -m scripts.rebuild_chunk_table             # 执行重建
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import time
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# 关掉 SQL 回显
os.environ.setdefault("APP_ENV", "production")

from sqlalchemy import inspect, text  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.core.database import engine  # noqa: E402
import app.models  # noqa: F401,E402  确保模型注册
from app.models.ai_learning import PUBLIC_OWNER  # noqa: E402

TABLE = "ai_learning_chunk"
BACKUP_SUFFIX = ".pre-chg010.bak"


def _sqlite_path() -> str | None:
    """从 DATABASE_URL 解析出 sqlite 文件路径（非 sqlite 返回 None）。"""
    url = settings.database_url
    if not url.startswith("sqlite"):
        return None
    path = url.split("///", 1)[-1]
    return os.path.abspath(path)


def main() -> int:
    from app.core.database import engine
    from app.core.sqlite_maintenance import require_sqlite

    require_sqlite(engine)
    parser = argparse.ArgumentParser(description="重建 ai_learning_chunk 表（含部分唯一索引）")
    parser.add_argument("--dry-run", action="store_true", help="只报告，不修改")
    parser.add_argument("--no-backup", action="store_true", help="跳过备份（不推荐）")
    args = parser.parse_args()

    started = time.time()
    inspector = inspect(engine)
    if TABLE not in inspector.get_table_names():
        print(f"[ERROR] 表 {TABLE} 不存在，请先运行 python -m scripts.ingest_ai_learning")
        return 2

    existing_columns = {c["name"] for c in inspector.get_columns(TABLE)}
    needs_rebuild = "owner_user_id" not in existing_columns
    existing_indexes = {i["name"] for i in inspector.get_indexes(TABLE)}

    # ★ 中断恢复保护：若上次运行中途失败，会留下 <table>_old。
    # 此时**绝不能**再做一次 rename（会覆盖掉唯一的数据副本），
    # 必须先跑 scripts/_recover_chunk_old.py 把数据搬回去。
    all_tables = set(inspector.get_table_names())
    if f"{TABLE}_old" in all_tables:
        print(f"[ERROR] 检测到残留的 {TABLE}_old，说明上次重建中途失败。")
        print("        请先执行：python scripts/_recover_chunk_old.py")
        return 3

    print(f"数据库: {settings.database_url}")
    print(f"当前列: {sorted(existing_columns)}")
    print(f"当前索引: {sorted(existing_indexes)}")
    print(f"是否需要重建: {needs_rebuild}")

    if not needs_rebuild:
        print("[SKIP] owner_user_id 已存在，无需重建。")
        return 0

    if args.dry_run:
        with engine.connect() as conn:
            total = conn.execute(text(f"SELECT COUNT(*) FROM {TABLE}")).scalar()
            orphans = conn.execute(
                text(
                    "SELECT COUNT(*) FROM ai_learning_review r "
                    f"LEFT JOIN {TABLE} k ON k.id = r.chunk_id WHERE k.id IS NULL"
                )
            ).scalar()
        print(f"[DRY-RUN] 将重建 {TABLE}：现存 {total} 行，孤儿 review 行 {orphans} 行")
        print("[DRY-RUN] 未做任何修改。")
        return 0

    # ---- 备份 ----
    db_path = _sqlite_path()
    if db_path and os.path.exists(db_path):
        backup_path = db_path + BACKUP_SUFFIX
        if args.no_backup:
            print(f"[WARN] 已跳过备份（{backup_path}）")
        elif os.path.exists(backup_path):
            # ★ 已有备份时不再覆盖：旧备份可能是唯一的完好副本
            # （首次失败运行曾把 37 行数据留在 <table>_old，而备份被新状态覆盖会丢数据）
            stamped = backup_path + "." + datetime.now().strftime("%Y%m%d%H%M%S")
            shutil.copy2(db_path, stamped)
            print(f"[BACKUP] 已存在 {backup_path}，本次另存为 {stamped}")
        else:
            shutil.copy2(db_path, backup_path)
            print(f"[BACKUP] 已备份到 {backup_path}")

    with engine.connect() as conn:
        conn.execute(text("PRAGMA foreign_keys=off"))
        conn.commit()

        # ★ 先丢掉旧表上的索引：ALTER TABLE ... RENAME TO 会把索引一并带走
        # （索引仍挂在旧表上、名字不变），若不先删除，重建时
        # `CREATE INDEX ix_ai_learning_chunk_day` 会报 "already exists"。
        old_indexes = [i["name"] for i in inspector.get_indexes(TABLE)]
        for name in old_indexes:
            conn.execute(text(f"DROP INDEX IF EXISTS {name}"))
        conn.commit()
        print(f"[DROP] 已移除旧索引: {old_indexes}")

        # 用 ORM 定义生成新表 DDL（临时改名后 create 会按当前定义创建）
        conn.execute(text(f"ALTER TABLE {TABLE} RENAME TO {TABLE}_old"))
        conn.commit()

        from app.core.database import Base

        Base.metadata.tables[TABLE].create(bind=conn)
        conn.commit()

        # 拷贝数据：显式保留 id，存量全部视为平台课程卡
        columns = ", ".join(sorted(existing_columns))
        conn.execute(
            text(
                f"INSERT INTO {TABLE} (id, {columns.replace('id, ', '')}, owner_user_id, origin) "
                f"SELECT id, {columns.replace('id, ', '')}, '{PUBLIC_OWNER}', 'course' "
                f"FROM {TABLE}_old"
            )
        )
        conn.commit()

        conn.execute(text(f"DROP TABLE {TABLE}_old"))
        conn.execute(
            text(
                f"CREATE UNIQUE INDEX IF NOT EXISTS uq_chunk_public_day_anchor "
                f"ON {TABLE} (day, anchor) WHERE owner_user_id = '{PUBLIC_OWNER}'"
            )
        )
        conn.execute(
            text(
                f"CREATE UNIQUE INDEX IF NOT EXISTS uq_chunk_owner_day_anchor "
                f"ON {TABLE} (owner_user_id, day, anchor) WHERE owner_user_id <> '{PUBLIC_OWNER}'"
            )
        )
        conn.commit()
        conn.execute(text("PRAGMA foreign_keys=on"))

        # ---- 校验 ----
        total = conn.execute(text(f"SELECT COUNT(*) FROM {TABLE}")).scalar()
        owner_counts = conn.execute(
            text(f"SELECT owner_user_id, COUNT(*) FROM {TABLE} GROUP BY owner_user_id")
        ).fetchall()
        orphans = conn.execute(
            text(
                "SELECT COUNT(*) FROM ai_learning_review r "
                f"LEFT JOIN {TABLE} k ON k.id = r.chunk_id WHERE k.id IS NULL"
            )
        ).scalar()
        indexes = [
            r[0]
            for r in conn.execute(
                text(f"SELECT name FROM sqlite_master WHERE type='index' AND tbl_name='{TABLE}'")
            ).fetchall()
        ]

    elapsed = int((time.time() - started) * 1000)
    print(f"[OK] 重建完成，{TABLE} 现有 {total} 行")
    print(f"     owner 分布: {owner_counts}")
    print(f"     索引: {sorted(indexes)}")
    print(f"     孤儿 review 行: {orphans}（期望 0）")
    print(f"     耗时 {elapsed} ms")

    if orphans:
        print("[ERROR] 存在孤儿 review 行，请用备份回滚后排查！")
        return 1
    for required in ("uq_chunk_public_day_anchor", "uq_chunk_owner_day_anchor"):
        if required not in indexes:
            print(f"[ERROR] 缺少必需索引 {required}")
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
