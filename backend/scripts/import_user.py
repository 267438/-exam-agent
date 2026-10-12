"""
跨库并入单个用户的全部数据（把「另一台机器」上的账号搬到本机）。

背景
----
账号与学习进度都只存在各自的 SQLite 文件里（项目没有迁移工具）。
换机器时若不想要「整库覆盖」，而只想保留**目标账号**又保留**本机已有账号**，
就需要按用户「并入」，而不是覆盖。

本脚本从 ``--src`` 指定的源库读取指定用户的全部行，写入本机库：

- 只搬该用户的数据，**不动**其他账号（例如本机的 admin）；
- **跳过平台公共课程卡**（``owner_user_id='__public__'``）——那是只读共享资产，
  本机已由 ``ingest_ai_learning`` 生成，重复搬入会撞部分唯一索引；
- 跨表外键**按自然键重映射**，绝不直接拷贝 id：
  * ``ai_learning_review.chunk_id`` → ``ai_learning_chunk`` 的 ``(owner_user_id, day, anchor)``
  * ``custom_course_*`` 的 ``course_id`` → 新插入的 ``custom_course.id``
- 全程**一个事务**：失败自动回滚，不会留下半套数据；
- 写入前自动备份本机库；
- ``--dry-run`` 走完全相同的代码路径，最后回滚，因此「演练结果 == 实际结果」。

用法（在 backend/ 目录下执行）
------------------------------
    python -m scripts.import_user --src "D:/tmp/exam_agent.db" --dry-run
    python -m scripts.import_user --src "D:/tmp/exam_agent.db" --username huxiaodong --yes

说明：目标账号已存在时直接拒绝执行（避免重复搬入造成重复行）。
"""

from __future__ import annotations

import argparse
import os
import shutil
import sqlite3
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("APP_ENV", "production")

from app.core.config import settings  # noqa: E402

# 与 app/models/ai_learning.py 的 PUBLIC_OWNER 保持一致
PUBLIC_OWNER = "__public__"

# 直接按 user_id 过滤、不涉及跨表外键的表
SIMPLE_USER_TABLES = (
    "ai_learning_progress",
    "wrong_questions",
    "user_profiles",
    "study_plans",
)

# 通过 custom_course.id 关联的子表
CUSTOM_COURSE_CHILD_TABLES = (
    "custom_course_material",
    "custom_course_chunk",
    "custom_course_lesson",
    "custom_course_progress",
)


# ==================== 基础工具 ====================

def _db_file_path(url: str) -> str:
    """从 SQLAlchemy 的 sqlite URL 解析出文件路径。"""
    prefix = "sqlite:///"
    if not url.startswith(prefix):
        raise SystemExit(f"本脚本只支持 SQLite 库，当前 DATABASE_URL={url}")
    return url[len(prefix):]


def _table_exists(conn: sqlite3.Connection, table: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
    ).fetchone()
    return row is not None


def _columns(conn: sqlite3.Connection, table: str) -> list[str]:
    return [r[1] for r in conn.execute(f'PRAGMA table_info("{table}")')]


def _select(conn: sqlite3.Connection, table: str, where: str, params: tuple) -> list:
    conn.row_factory = sqlite3.Row
    return conn.execute(f'SELECT * FROM "{table}" WHERE {where}', params).fetchall()


def _insert_rows(
    conn: sqlite3.Connection,
    table: str,
    dst_cols: list[str],
    rows: list,
    *,
    skip_id: bool = True,
) -> tuple[list[int], list[str]]:
    """
    按「源列 ∩ 目标列」插入，容忍两库 schema 漂移。

    Returns:
        (新行 id 列表, 实际写入的列名列表)
    """
    src_cols = list(rows[0].keys())
    cols = [c for c in src_cols if c in dst_cols]
    if skip_id:
        cols = [c for c in cols if c != "id"]
    if not cols:
        raise SystemExit(f"{table}: 源库与目标库没有公共列，无法搬入")

    col_sql = ",".join(f'"{c}"' for c in cols)
    ph = ",".join("?" * len(cols))
    sql = f'INSERT INTO "{table}" ({col_sql}) VALUES ({ph})'

    new_ids: list[int] = []
    for r in rows:
        cur = conn.execute(sql, [r[c] for c in cols])
        new_ids.append(int(cur.lastrowid))
    return new_ids, cols


class Report:
    """收集并打印搬运行数。"""

    def __init__(self) -> None:
        self.rows: list[tuple[str, str, int]] = []

    def add(self, table: str, action: str, n: int) -> None:
        if n:
            self.rows.append((table, action, n))

    def print(self) -> None:
        if not self.rows:
            print("  （没有需要搬入的行）")
            return
        width = max(len(t) for t, _, _ in self.rows)
        for table, action, n in self.rows:
            print(f"  {table:<{width}}  {action:<10} {n} 行")


# ==================== 搬运逻辑 ====================

def _resolve_chunk_id(
    dst: sqlite3.Connection,
    src: sqlite3.Connection,
    src_chunk_id: int,
    dst_chunk_cols: list[str],
    chunk_map: dict[int, int],
    report: Report,
) -> int | None:
    """
    把源库的 chunk id 解析成目标库的 chunk id。

    公共卡（``__public__``）在本机已存在，按自然键查；
    用户私有卡若缺失则补插，并按 ``(owner, day, anchor)`` 建映射。
    """
    if src_chunk_id in chunk_map:
        return chunk_map[src_chunk_id]

    src.row_factory = sqlite3.Row
    row = src.execute(
        "SELECT * FROM ai_learning_chunk WHERE id=?", (src_chunk_id,)
    ).fetchone()
    if row is None:
        return None

    owner = row["owner_user_id"]
    if owner == PUBLIC_OWNER:
        found = dst.execute(
            "SELECT id FROM ai_learning_chunk "
            "WHERE owner_user_id=? AND day=? AND anchor=?",
            (owner, row["day"], row["anchor"]),
        ).fetchone()
        dst_id = int(found[0]) if found else None
        if dst_id is None:
            report.add("ai_learning_chunk", "缺失公共卡", 1)
        else:
            chunk_map[src_chunk_id] = dst_id
        return dst_id

    # 用户私有卡：本机没有就补插
    found = dst.execute(
        "SELECT id FROM ai_learning_chunk WHERE owner_user_id=? AND day=? AND anchor=?",
        (owner, row["day"], row["anchor"]),
    ).fetchone()
    if found is not None:
        dst_id = int(found[0])
    else:
        new_ids, _ = _insert_rows(dst, "ai_learning_chunk", dst_chunk_cols, [row])
        dst_id = new_ids[0]
        report.add("ai_learning_chunk", "补入私有卡", 1)
    chunk_map[src_chunk_id] = dst_id
    return dst_id


def run(src_path: str, dst_path: str, username: str, dry_run: bool) -> int:
    src = sqlite3.connect(f"file:{src_path}?mode=ro", uri=True)
    dst = sqlite3.connect(dst_path)
    report = Report()

    try:
        # ---------- 前置校验 ----------
        if not _table_exists(src, "users"):
            raise SystemExit("源库里没有 users 表 —— 确认这是 CHG-010 之后的库？")
        src.row_factory = sqlite3.Row
        user_row = src.execute("SELECT * FROM users WHERE id=?", (username,)).fetchone()
        if user_row is None:
            raise SystemExit(f"源库里没有账号 {username!r}")

        if not _table_exists(dst, "users"):
            raise SystemExit("目标库里没有 users 表 —— 请先启动一次后端让 create_all 建表")

        exists = dst.execute("SELECT 1 FROM users WHERE id=?", (username,)).fetchone()
        if exists:
            raise SystemExit(
                f"目标库已存在账号 {username!r} —— 拒绝重复搬入。\n"
                f"  若确认要重来，请先从目标库删除该用户的全部行，或直接用源库整库覆盖。"
            )

        print(f"源库  : {src_path}")
        print(f"目标库: {dst_path}")
        print(f"账号  : {username}")
        print(f"模式  : {'DRY-RUN（最后回滚，不落盘）' if dry_run else '实际写入'}")
        print("-" * 62)

        # ---------- 单事务搬运 ----------
        dst.execute("BEGIN")

        # 1) 账号本体（id 就是用户名，必须原样保留，含口令哈希）
        dst_user_cols = _columns(dst, "users")
        _insert_rows(dst, "users", dst_user_cols, [user_row], skip_id=False)
        report.add("users", "搬入账号", 1)

        # 2) 无跨表外键的用户数据
        for table in SIMPLE_USER_TABLES:
            if not _table_exists(src, table):
                continue
            rows = _select(src, table, "user_id=?", (username,))
            if not rows:
                continue
            _insert_rows(dst, table, _columns(dst, table), rows)
            report.add(table, "搬入", len(rows))

        # 3) 间隔复习（chunk_id 需按自然键重映射）
        if _table_exists(src, "ai_learning_review") and _table_exists(dst, "ai_learning_review"):
            dst_chunk_cols = _columns(dst, "ai_learning_chunk")
            dst_review_cols = _columns(dst, "ai_learning_review")
            reviews = _select(src, "ai_learning_review", "user_id=?", (username,))
            chunk_map: dict[int, int] = {}
            moved = 0
            for r in reviews:
                dst_chunk_id = _resolve_chunk_id(
                    dst, src, r["chunk_id"], dst_chunk_cols, chunk_map, report
                )
                if dst_chunk_id is None:
                    report.add("ai_learning_review", "跳过(无对应卡)", 1)
                    continue
                cols = [c for c in r.keys() if c in dst_review_cols and c != "id"]
                vals = []
                for c in cols:
                    vals.append(dst_chunk_id if c == "chunk_id" else r[c])
                dst.execute(
                    f'INSERT INTO "ai_learning_review" '
                    f'({",".join(chr(34) + c + chr(34) for c in cols)}) '
                    f'VALUES ({",".join("?" * len(cols))})',
                    vals,
                )
                moved += 1
            report.add("ai_learning_review", "搬入", moved)

        # 4) 自定义课程（父表新建后，子表按新 id 重映射）
        if _table_exists(src, "custom_course"):
            courses = _select(src, "custom_course", "user_id=?", (username,))
            if courses:
                new_ids, _ = _insert_rows(
                    dst, "custom_course", _columns(dst, "custom_course"), courses
                )
                report.add("custom_course", "搬入", len(courses))
                course_map = {
                    int(old["id"]): new for old, new in zip(courses, new_ids)
                }
                for table in CUSTOM_COURSE_CHILD_TABLES:
                    if not _table_exists(src, table):
                        continue
                    dst_cols = _columns(dst, table)
                    moved = 0
                    for old_id, new_id in course_map.items():
                        children = _select(src, table, "course_id=?", (old_id,))
                        for ch in children:
                            cols = [c for c in ch.keys() if c in dst_cols and c != "id"]
                            vals = [
                                new_id if c == "course_id" else ch[c] for c in cols
                            ]
                            dst.execute(
                                f'INSERT INTO "{table}" '
                                f'({",".join(chr(34) + c + chr(34) for c in cols)}) '
                                f'VALUES ({",".join("?" * len(cols))})',
                                vals,
                            )
                            moved += 1
                    report.add(table, "搬入", moved)

        # ---------- 收尾 ----------
        if dry_run:
            dst.rollback()
        else:
            dst.commit()

        print()
        report.print()
        print("-" * 62)
        if dry_run:
            print("[DRY-RUN] 已回滚，目标库未改动。确认无误后加 --yes 实际执行。")
        else:
            print("[OK] 已提交。")
        return 0

    except Exception:
        dst.rollback()
        raise
    finally:
        src.close()
        dst.close()


def main() -> int:
    from app.core.database import engine
    from app.core.sqlite_maintenance import require_sqlite

    require_sqlite(engine)
    ap = argparse.ArgumentParser(
        description="把源库里某个账号的全部数据并入本机库（保留本机其它账号）"
    )
    ap.add_argument("--src", required=True, help="源库路径（另一台机器的 exam_agent.db）")
    ap.add_argument("--dst", default=None, help="目标库路径，默认取 DATABASE_URL")
    ap.add_argument("--username", default="huxiaodong", help="要搬入的账号 id")
    ap.add_argument("--dry-run", action="store_true", help="只演练并回滚，不落盘")
    ap.add_argument("--yes", action="store_true", help="确认实际写入（非 dry-run 必需）")
    args = ap.parse_args()

    src_path = os.path.abspath(args.src)
    dst_path = os.path.abspath(args.dst or _db_file_path(settings.database_url))

    if not os.path.isfile(src_path):
        raise SystemExit(f"源库不存在: {src_path}")
    if src_path == dst_path:
        raise SystemExit("源库与目标库是同一个文件，拒绝执行")
    if not args.dry_run and not args.yes:
        raise SystemExit("实际写入需要显式加 --yes（先用 --dry-run 演练）")

    # 写入前先备份目标库
    if not args.dry_run:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_dir = os.path.join(os.path.dirname(dst_path), "_backup")
        os.makedirs(backup_dir, exist_ok=True)
        backup = os.path.join(backup_dir, f"exam_agent_before_import_{stamp}.db")
        shutil.copy2(dst_path, backup)
        print(f"[备份] 目标库已备份到 {backup}")

    return run(src_path, dst_path, args.username, args.dry_run)


if __name__ == "__main__":
    raise SystemExit(main())
