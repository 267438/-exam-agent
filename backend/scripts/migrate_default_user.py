"""
历史数据归属迁移：`default` → 真实账号（CHG-010 / 方案 §5.5、P3）

背景
----
多用户化之前，全库唯一的用户标识是字面量 `"default"`。
那是**唯一历史学习者**的真实数据（进度、小测成绩、错题、复习调度、画像、计划），
不能丢弃，也不能让它变成人人可见的公共数据。

本脚本把五张业务表（+ 私有资料卡）中 `user_id='default'` 的行迁移到指定账号。

顺带修复（方案 L2 的数据面）
---------------------------
把该用户既有进度记录里的「薄弱点记录」回填到 `ai_learning_review.is_weak`。
`is_weak` 是「用户薄弱点」的权威字段；chunk 上的同名列另有语义
（课程预设的复习块，属课程结构属性，不随用户变化）。

用法（在 backend/ 目录下执行）
------------------------------
    python -m scripts.migrate_default_user --dry-run                    # 只看影响行数
    python -m scripts.migrate_default_user --username huxiaodong --password 'Abcd1234'
    python -m scripts.migrate_default_user --username huxiaodong --password 'Abcd1234' --yes

说明：不自动回滚。执行前请确认已有数据库备份（脚本会提示备份命令）。
"""

from __future__ import annotations

import argparse
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

os.environ.setdefault("APP_ENV", "production")

from sqlalchemy.orm import Session  # noqa: E402

from app.core.database import SessionLocal  # noqa: E402
import app.models  # noqa: F401,E402
from app.models.ai_learning import (  # noqa: E402
    AiLearningChunk,
    AiLearningProgress,
    AiLearningReview,
    PUBLIC_OWNER,
)
from app.models.study_plan import StudyPlan  # noqa: E402
from app.models.user import User  # noqa: E402
from app.models.user_profile import UserProfile  # noqa: E402
from app.models.wrong_question import WrongQuestion  # noqa: E402
from app.repositories.user_repository import UserRepository  # noqa: E402
from app.services.security import hash_password  # noqa: E402

LEGACY_USER = "default"

# 需要迁移 user_id 的表：(模型, 中文说明)
MIGRATE_MODELS = [
    (AiLearningProgress, "ai_learning_progress（学习进度/小测成绩）"),
    (AiLearningReview, "ai_learning_review（间隔复习调度）"),
    (WrongQuestion, "wrong_questions（错题本）"),
    (UserProfile, "user_profiles（用户画像）"),
    (StudyPlan, "study_plans（学习计划）"),
]


def count_rows(db: Session) -> dict[str, int]:
    """统计 legacy 用户在各表的行数。"""
    counts: dict[str, int] = {}
    for model, label in MIGRATE_MODELS:
        counts[label] = (
            db.query(model).filter(model.user_id == LEGACY_USER).count()
        )
    counts["ai_learning_chunk（用户私有资料卡）"] = (
        db.query(AiLearningChunk)
        .filter(AiLearningChunk.owner_user_id == LEGACY_USER)
        .count()
    )
    return counts


def backfill_weak_points(db: Session, target_user: str) -> int:
    """
    把该用户进度记录里的薄弱点回填为 `ai_learning_review.is_weak`（方案 L2）。

    回填范围：该用户复习行中，所属 chunk 的 `day` 落在有薄弱点记录的 day 上。
    这是保守做法——笔记里的薄弱点描述是自然语言，无法精确映射到单张卡；
    按「天」映射是可得的最接近语义，且与 `_dedupe_weak_points` 的展示口径一致。

    Returns:
        更新的 review 行数
    """
    from datetime import date, timedelta

    rows = (
        db.query(AiLearningProgress)
        .filter(AiLearningProgress.user_id == target_user)
        .all()
    )
    weak_days = {r.day for r in rows if r.weak_points}
    if not weak_days:
        return 0

    reviews = (
        db.query(AiLearningReview, AiLearningChunk)
        .join(AiLearningChunk, AiLearningReview.chunk_id == AiLearningChunk.id)
        .filter(AiLearningReview.user_id == target_user)
        .all()
    )
    today = date.today()
    updated = 0
    for review, chunk in reviews:
        # 课程预设的复习块本就属高风险点，一并保留
        should_be_weak = chunk.day in weak_days or bool(chunk.is_weak)
        if review.is_weak == should_be_weak:
            continue
        review.is_weak = should_be_weak
        if should_be_weak:
            # 薄弱点的复习间隔上限压到 7 天，且立刻到期（与既有教学策略一致）
            review.interval_days = min(review.interval_days or 1, 7)
            review.status = "pending"
            review.due_date = today.isoformat()
        updated += 1
    return updated


def main() -> int:
    from app.core.database import engine
    from app.core.sqlite_maintenance import require_sqlite

    require_sqlite(engine)
    parser = argparse.ArgumentParser(description="把 default 用户的历史数据迁移到真实账号")
    parser.add_argument("--username", help="目标用户名（同时是 users.id）")
    parser.add_argument("--password", help="目标账号密码（不传则交互式输入）")
    parser.add_argument("--display-name", default="", help="展示名")
    parser.add_argument("--dry-run", action="store_true", help="只报告影响行数，不修改")
    parser.add_argument("--yes", action="store_true", help="跳过确认提示")
    args = parser.parse_args()

    started = time.time()
    db = SessionLocal()
    try:
        print(f"数据库: sqlite:///{os.path.abspath('exam_agent.db')}")
        print(f"legacy 用户: {LEGACY_USER!r}")
        print()
        print("待迁移行数：")
        counts = count_rows(db)
        total = sum(counts.values())
        for label, n in counts.items():
            print(f"  {label}: {n}")
        print(f"  合计: {total}")
        print()

        if total == 0:
            print("[SKIP] 没有需要迁移的 historical 数据（可能已迁移过）。")
            return 0

        if args.dry_run:
            print("[DRY-RUN] 未做任何修改。")
            print("          执行前请先备份：copy exam_agent.db exam_agent.db.bak")
            return 0

        # ---- 目标账号 ----
        username = args.username
        if not username:
            print("[ERROR] 必须指定 --username（它就是业务表的 user_id）")
            return 2
        password = args.password
        if not password:
            import getpass

            password = getpass.getpass(f"为 {username} 设置密码: ")
            if len(password) < 8:
                print("[ERROR] 密码长度至少 8 位")
                return 2

        repo = UserRepository(db)
        target = repo.get_by_id(username)
        if target is None:
            if not args.yes:
                print(f"将创建账号 {username!r} 并接管 {total} 行历史数据。")
                print("⚠️  此操作不可自动回滚，请确认已备份数据库。")
                answer = input("继续？(yes/no): ").strip().lower()
                if answer not in ("y", "yes"):
                    print("已取消。")
                    return 1
            target = repo.create(
                user_id=username,
                password_hash=hash_password(password),
                display_name=args.display_name or username,
            )
            print(f"[CREATE] 已创建账号 {username!r}")
        else:
            print(f"[INFO] 账号 {username!r} 已存在，将把历史数据归到该账号")

        if target.id == LEGACY_USER:
            print("[ERROR] 目标账号不能是 'default'（否则无法区分迁移前后）")
            return 2

        # ---- 迁移五张业务表 ----
        print()
        for model, label in MIGRATE_MODELS:
            n = (
                db.query(model)
                .filter(model.user_id == LEGACY_USER)
                .update({model.user_id: username}, synchronize_session=False)
            )
            print(f"  迁移 {label}: {n} 行")

        # ---- 私有资料卡 ----
        n_chunks = (
            db.query(AiLearningChunk)
            .filter(AiLearningChunk.owner_user_id == LEGACY_USER)
            .update({AiLearningChunk.owner_user_id: username}, synchronize_session=False)
        )
        if n_chunks:
            print(f"  迁移 ai_learning_chunk（私有资料卡）: {n_chunks} 行")
        # 注意：公共课程卡（owner='__public__'）不受影响

        db.commit()

        # ---- 回填薄弱点（L2 数据面）----
        updated = backfill_weak_points(db, username)
        db.commit()
        print(f"  回填 ai_learning_review.is_weak: {updated} 行")

        # ---- 标记已播种，防止被 _ensure_user_seeded 二次覆盖 ----
        if target.seeded_at is None:
            repo.mark_seeded(target)
            print("  已设置 users.seeded_at（防止二次播种覆盖历史进度）")

        # ---- 校验 ----
        print()
        left = {
            label: db.query(model).filter(model.user_id == LEGACY_USER).count()
            for model, label in MIGRATE_MODELS
        }
        left_chunks = (
            db.query(AiLearningChunk)
            .filter(AiLearningChunk.owner_user_id == LEGACY_USER)
            .count()
        )
        now_counts = {
            label: db.query(model).filter(model.user_id == username).count()
            for model, label in MIGRATE_MODELS
        }

        print("迁移后校验：")
        print(f"  残留 default 行: {left}（期望全部 0），私有卡 {left_chunks}（期望 0）")
        print(f"  {username} 名下: {now_counts}")
        weak_total = (
            db.query(AiLearningReview)
            .filter(AiLearningReview.user_id == username, AiLearningReview.is_weak.is_(True))
            .count()
        )
        print(f"  {username} 的薄弱点复习卡: {weak_total}")

        residue = sum(left.values()) + left_chunks
        elapsed = int((time.time() - started) * 1000)
        print(f"\n耗时 {elapsed} ms")
        if residue:
            print("[FAIL] 仍有残留行，请检查！")
            return 1
        print("[OK] 迁移完成，无残留 default 行")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
