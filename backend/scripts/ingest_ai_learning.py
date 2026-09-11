"""
大模型学习笔记入库脚本（幂等）。

用法（在 backend/ 目录下执行）：
    python -m scripts.ingest_ai_learning              # 增量 upsert
    python -m scripts.ingest_ai_learning --rebuild    # 先清空三张表再全量导入
    python -m scripts.ingest_ai_learning --docs DIR   # 指定笔记目录
    python -m scripts.ingest_ai_learning --dry-run    # 只解析不写库
    python -m scripts.ingest_ai_learning --check      # 校验解析覆盖，非零退出表示有丢块

幂等依据：ai_learning_chunk 的 (day, anchor) 唯一约束、
          ai_learning_progress 的 (user_id, day) 唯一约束。
"""

from __future__ import annotations

import argparse
import glob
import logging
import os
import sys
import time

# 允许以 `python -m scripts.ingest_ai_learning` 从 backend/ 运行
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# 关闭 SQL 回显：engine 在 app.core.database 导入时即按 APP_ENV 决定 echo，
# 因此必须在导入前设置。本脚本是 CLI 工具、批量写入，
# 在 APP_ENV=development 下 echo=True 会输出成千上万行无关 SQL，淹没结果。
# 若确实需要看 SQL，用 APP_ENV=development 显式覆盖再运行。
os.environ.setdefault("APP_ENV", "production")

from app.core.config import settings  # noqa: E402
from app.core.database import Base, SessionLocal, engine  # noqa: E402
import app.models  # noqa: F401,E402  确保模型注册到 Base.metadata
from app.models.ai_learning import (  # noqa: E402
    AiLearningChunk,
    AiLearningProgress,
    AiLearningReview,
    PUBLIC_OWNER,
)
from app.services.ai_learning_parser import ParsedDoc, parse_markdown  # noqa: E402

DEFAULT_USER_ID = "default"

# 每个 Day 文件应有的解析结果（用于 --check 校验，防止静默丢块）
EXPECTED_PER_DAY = {
    "knowledge": 3,
    "review": None,      # Day 3 有 3 个、Day 4 有 1 个，按实际校验
    "question": 3,
    "exercise": 1,
    "strategy": 1,
}


def resolve_docs_dir(override: str | None) -> str:
    """解析笔记目录：优先命令行，其次配置，相对路径按 backend/ 解析。"""
    raw = override or settings.ai_learning_docs_dir
    if os.path.isabs(raw):
        return raw
    backend_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.normpath(os.path.join(backend_root, raw))


def parse_all(docs_dir: str) -> tuple[list[ParsedDoc], list[str]]:
    """解析目录下全部 Markdown 文件。"""
    paths = sorted(glob.glob(os.path.join(docs_dir, "*.md")))
    docs: list[ParsedDoc] = []
    for path in paths:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        docs.append(parse_markdown(text, os.path.basename(path)))
    return docs, paths


def check_coverage(docs: list[ParsedDoc]) -> list[str]:
    """
    校验解析覆盖：每个 Day 文件必须解析出预期的块类型与数量。

    Returns:
        问题描述列表，空列表表示通过
    """
    problems: list[str] = []
    for doc in docs:
        if doc.day == 0:
            continue
        counts: dict[str, int] = {}
        for ch in doc.chunks:
            counts[ch.section_type] = counts.get(ch.section_type, 0) + 1
        for section, expected in EXPECTED_PER_DAY.items():
            if expected is None:
                continue
            actual = counts.get(section, 0)
            if actual != expected:
                problems.append(
                    f"{doc.source_file}: {section} 期望 {expected} 个，实际 {actual} 个"
                )
        if not doc.progress:
            problems.append(f"{doc.source_file}: 未解析到【学习进度记录】")
        elif not doc.progress.study_date:
            problems.append(f"{doc.source_file}: 学习进度记录缺少日期")
    return problems


def upsert_chunks(db, docs: list[ParsedDoc]) -> int:
    """
    写入**平台公共课程**知识卡，按 (owner_user_id='__public__', day, anchor) upsert。

    ★ CHG-010：`owner_user_id` 固定为 PUBLIC_OWNER，`origin='course'`。
    本函数只碰公共课程卡，**绝不触碰任何用户私有资料**。
    """
    written = 0
    for doc in docs:
        for ch in doc.chunks:
            fields = {
                "owner_user_id": PUBLIC_OWNER,
                "origin": "course",
                "section_type": ch.section_type,
                "sub_types": ch.sub_types,
                "seq": ch.seq,
                "title": ch.title,
                "content": ch.content,
                "options": ch.options,
                "java_code": ch.java_code,
                "tags": ch.tags,
                "is_weak": ch.is_weak,
                "source_file": ch.source_file,
                "char_count": ch.char_count,
            }
            row = (
                db.query(AiLearningChunk)
                .filter(
                    AiLearningChunk.owner_user_id == PUBLIC_OWNER,
                    AiLearningChunk.day == ch.day,
                    AiLearningChunk.anchor == ch.anchor,
                )
                .first()
            )
            if row:
                for key, value in fields.items():
                    setattr(row, key, value)
            else:
                db.add(AiLearningChunk(day=ch.day, anchor=ch.anchor, **fields))
            written += 1
    return written


def delete_public_chunks(db) -> int:
    """
    只删除**平台公共课程卡**（`--rebuild` 使用）。

    ★ CHG-010 / 方案 L10：旧实现对 ai_learning_chunk / progress / review
    三张表执行无 where 的 `query(model).delete()`，多用户化后会
    **抹掉全部用户的学习进度、小测成绩、复习调度与私有资料**。

    现在只清公共课程卡——用户维度的数据一律不动，由各自的
    `_ensure_user_seeded` / 用户操作维护。
    """
    deleted = (
        db.query(AiLearningChunk)
        .filter(AiLearningChunk.owner_user_id == PUBLIC_OWNER)
        .delete(synchronize_session=False)
    )
    return int(deleted or 0)


def upsert_progress(db, docs: list[ParsedDoc], user_id: str) -> int:
    """写入学习进度；教练日志中的成绩等提示作为补充合并进来。"""
    written = 0

    def _get(day: int) -> AiLearningProgress | None:
        if not day:
            return None
        return (
            db.query(AiLearningProgress)
            .filter(AiLearningProgress.user_id == user_id, AiLearningProgress.day == day)
            .first()
        )

    # 1) 先写 Day 文件里的进度块
    for doc in docs:
        if not doc.progress:
            continue
        p = doc.progress
        fields = {
            "study_date": p.study_date,
            "topic": p.topic,
            "mastery_status": p.mastery_status,
            "interval_note": p.interval_note,
            "learned_points": p.learned_points,
            "pending_route": p.pending_route,
            "weak_points": p.weak_points,
            "source_file": p.source_file,
        }
        row = _get(p.day)
        if row:
            for key, value in fields.items():
                setattr(row, key, value)
        else:
            db.add(AiLearningProgress(user_id=user_id, day=p.day, **fields))
        written += 1

    db.flush()

    # 2) 再合并教练日志里的补充信息（小测成绩等，笔记正文并不含答案）
    for doc in docs:
        for day, hint in (doc.log_hints or {}).items():
            row = _get(day)
            if not row:
                db.add(
                    AiLearningProgress(
                        user_id=user_id,
                        day=day,
                        mastery_status="待评估",
                        source_file=doc.source_file,
                        **{
                            k: v
                            for k, v in hint.items()
                            if k in {"quiz_score", "quiz_total", "quiz_taken", "interval_note"}
                        },
                    )
                )
            else:
                if "quiz_score" in hint:
                    row.quiz_score = hint["quiz_score"]
                if "quiz_total" in hint:
                    row.quiz_total = hint["quiz_total"]
                if "quiz_taken" in hint:
                    row.quiz_taken = hint["quiz_taken"]
                if hint.get("interval_note") and not row.interval_note:
                    row.interval_note = hint["interval_note"]
            written += 1

    return written


def seed_reviews(db, user_id: str) -> int:
    """
    初始化间隔复习调度。

    以第一天学习日期（2026-08-07）为基准，按基础间隔序列 [1,2,4,7,15,30]
    给每张 knowledge / review 卡生成首个到期日。由于学习者长期未复习，
    会立刻产出一批逾期项——这正是「间隔预警」场景要呈现的。
    """
    base_date = (
        db.query(AiLearningProgress)
        .filter(AiLearningProgress.user_id == user_id, AiLearningProgress.study_date != "")
        .order_by(AiLearningProgress.study_date.asc())
        .first()
    )
    if not base_date:
        return 0

    from datetime import date, timedelta

    def _parse(value: str) -> date | None:
        try:
            y, m, d = (int(x) for x in value.split("-"))
            return date(y, m, d)
        except Exception:
            return None

    start = _parse(base_date.study_date)
    if not start:
        return 0

    cards = (
        db.query(AiLearningChunk)
        .filter(AiLearningChunk.section_type.in_(("knowledge", "review")))
        .all()
    )

    created = 0
    for card in cards:
        # 每张卡按其所属 Day 的学习日期起算，找不到则该 Day 的日期
        row = (
            db.query(AiLearningProgress)
            .filter(AiLearningProgress.user_id == user_id, AiLearningProgress.day == card.day)
            .first()
        )
        card_start = _parse(row.study_date) if row and row.study_date else start
        interval = 1
        due_date = (card_start + timedelta(days=interval)).isoformat()

        existing = (
            db.query(AiLearningReview)
            .filter(
                AiLearningReview.user_id == user_id,
                AiLearningReview.chunk_id == card.id,
            )
            .first()
        )
        if existing:
            if not existing.last_reviewed_at:
                existing.due_date = due_date
                existing.interval_days = interval
            continue
        db.add(
            AiLearningReview(
                user_id=user_id,
                chunk_id=card.id,
                due_date=due_date,
                interval_days=interval,
                status="pending",
            )
        )
        created += 1
    return created


def main() -> int:
    parser = argparse.ArgumentParser(description="大模型学习笔记入库")
    parser.add_argument("--docs", help="笔记目录（默认取配置 AI_LEARNING_DOCS_DIR）")
    parser.add_argument("--rebuild", action="store_true", help="先清空三张表再全量导入")
    parser.add_argument("--dry-run", action="store_true", help="只解析不写库")
    parser.add_argument("--check", action="store_true", help="校验覆盖完整性，失败非零退出")
    parser.add_argument("--no-reviews", action="store_true", help="跳过间隔复习调度初始化")
    parser.add_argument(
        "--user-id",
        default=None,
        help="可选：为该用户写入进度与复习调度（迁移/排障用）。"
        "默认不写任何用户数据——用户基线由 app 侧按已认证身份播种。",
    )
    args = parser.parse_args()

    started = time.time()
    docs_dir = resolve_docs_dir(args.docs)
    if not os.path.isdir(docs_dir):
        print(f"[ERROR] 笔记目录不存在：{docs_dir}", file=sys.stderr)
        return 2

    docs, paths = parse_all(docs_dir)
    if not paths:
        print(f"[ERROR] 目录下没有 Markdown 文件：{docs_dir}", file=sys.stderr)
        return 2

    total_chunks = sum(len(d.chunks) for d in docs)
    by_section: dict[str, int] = {}
    for doc in docs:
        for ch in doc.chunks:
            by_section[ch.section_type] = by_section.get(ch.section_type, 0) + 1

    print(f"笔记目录：{docs_dir}")
    print(f"解析文件：{len(paths)} 个，知识卡 {total_chunks} 个 {by_section}")

    problems = check_coverage(docs)
    if problems:
        print("[WARN] 覆盖校验发现问题：")
        for p in problems:
            print(f"  - {p}")
        if args.check:
            return 1

    if args.dry_run:
        print("[DRY-RUN] 未写库。")
        return 0

    Base.metadata.create_all(bind=engine)

    db = SessionLocal()
    try:
        if args.rebuild:
            # ★ CHG-010 / L10：只重建**公共课程卡**。
            # 旧实现无 where 删除 chunk/progress/review 三张表，多用户化后
            # 会抹掉所有用户的学习进度、小测成绩、复习调度与私有资料。
            removed = delete_public_chunks(db)
            db.commit()
            print(f"[REBUILD] 已清除 {removed} 张公共课程卡（用户数据一律保留）")

        chunks_written = upsert_chunks(db, docs)
        db.commit()

        # ★ 进度与复习调度不再由 ingest 为「某一个用户」写入。
        # 课程是公共的；用户态基线由 app 侧的 `_ensure_user_seeded`
        # 在用户首次访问学习模块时按自己的身份播种（CHG-010 / §6.6）。
        progress_written = 0
        reviews_created = 0
        if args.user_id:
            # 仅当显式指定 --user-id 时才为该作者写进度（迁移/排障用），
            # 默认不再有任何隐式用户。
            progress_written = upsert_progress(db, docs, args.user_id)
            db.commit()
            if not args.no_reviews:
                reviews_created = seed_reviews(db, args.user_id)
                db.commit()

        # 校验落库结果
        db_chunks = db.query(AiLearningChunk).count()
        public_chunks = (
            db.query(AiLearningChunk)
            .filter(AiLearningChunk.owner_user_id == PUBLIC_OWNER)
            .count()
        )
        db_progress = db.query(AiLearningProgress).count()
        db_reviews = db.query(AiLearningReview).count()
    finally:
        db.close()

    elapsed = int((time.time() - started) * 1000)
    print(
        f"[OK] chunks_upserted={chunks_written} progress_upserted={progress_written} "
        f"reviews_created={reviews_created}"
    )
    print(
        f"     库内合计：chunk={db_chunks}（公共 {public_chunks}） "
        f"progress={db_progress} review={db_reviews}"
    )
    print(f"     耗时 {elapsed} ms")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
