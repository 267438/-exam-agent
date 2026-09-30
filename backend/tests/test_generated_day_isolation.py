"""
★ 按需生成 Day 的跨用户隔离回归测试。

覆盖「按需生成下一日课程」的三条硬约束：

1. **待审不可学**：生成结果先落在 ai_learning_generated_day,审核通过前
   取课/取题/门控都读不到它（fail-safe:待审内容根本不在 chunk 表里）。
2. **生成物私有**：A 生成的 Day N+1 绝不能被 B 看到、取到题,
   也不能出现在 B 的「有内容的天 / 有题目的天」里。
3. **审核幂等**：重复 approve 不会产生重复卡片。

另外回归一个**既有缺陷**:`list_lesson_chunks` 等查询原先没有 owner 过滤,
导致任何用户新增的私有资料（默认 day=1）会出现在所有用户的 Day 1 课程里。

在**数据库副本**上运行,绝不触碰 backend/exam_agent.db 真实数据。

运行：
    cd backend && python tests/test_generated_day_isolation.py
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND_DIR)

# Windows 控制台 GBK：强制 UTF-8，避免打印中文失败导致测试假故障
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, ValueError):
    pass

# ---- 必须在 import app.* 之前把 DATABASE_URL 指向副本 ----
SRC_DB = os.path.join(BACKEND_DIR, "exam_agent.db")
if not os.path.exists(SRC_DB):
    print(f"SKIP: 找不到源数据库 {SRC_DB}（需先执行 python -m scripts.ingest_ai_learning）")
    sys.exit(0)

_TMP_DIR = tempfile.mkdtemp(prefix="exam_agent_gen_isolation_")
_TEST_DB = os.path.join(_TMP_DIR, "exam_agent.db")
shutil.copy2(SRC_DB, _TEST_DB)
os.environ["DATABASE_URL"] = "sqlite:///" + _TEST_DB.replace("\\", "/")
os.environ["APP_ENV"] = "production"
os.environ.setdefault("AUTH_SECRET_KEY", "generation-isolation-test-secret")

from app.core.database import Base, SessionLocal, engine  # noqa: E402
from app.core.database import align_public_course_schema  # noqa: E402

align_public_course_schema()
from app.models import AiLearningProgress, User  # noqa: E402
from app.models.ai_learning_generated_day import AiLearningGeneratedDay  # noqa: E402
from app.repositories.ai_learning_repository import AiLearningRepository  # noqa: E402
from app.services.ai_learning_service import (  # noqa: E402
    GenerationError,
    ai_learning_service,
)
from app.services.security import hash_password  # noqa: E402

# 建出本次新增的表（副本来自真实库,新表尚未存在）
Base.metadata.create_all(bind=engine)

failures: list[str] = []
USER_A = "gen_isolation_a"
USER_B = "gen_isolation_b"
TARGET_DAY = 5


def check(name: str, condition, expected=None, actual=None) -> None:
    """记录一条断言结果。"""
    if condition:
        print(f"  [PASS] {name}")
    else:
        detail = "" if expected is None else f" 期望={expected!r} 实际={actual!r}"
        print(f"  [FAIL] {name}{detail}")
        failures.append(name)


def _knowledge(i: int) -> dict:
    """构造一个结构合法的知识点块（正文需超过长度下限）。"""
    return {
        "title": f"知识点 {i}：隔离测试",
        "content_markdown": "用于测试的正文内容。" * 40,
        "sub_types": ["concept", "scenario", "interview"],
        "tags": ["isolation"],
    }


def _quiz(i: int) -> dict:
    """构造一道结构合法的单选题。"""
    return {
        "question": f"第 {i} 题题干",
        "options": [{"key": k, "text": f"选项 {k}"} for k in "ABCD"],
        "answer": "B",
        "explanation": f"第 {i} 题解析",
    }


def stub_payload(day: int) -> dict:
    """一份能通过 normalize_generated_day 的桩数据。"""
    return {
        "day": day,
        "topic": "隔离测试主题",
        "stage": "测试阶段",
        "difficulty": "★☆☆",
        "review": [{"title": "速查卡", "content": "上一日要点。"}],
        "knowledge": [_knowledge(1), _knowledge(2), _knowledge(3)],
        "exercise": [{"title": "练习目标：隔离测试", "content": "任务与验收标准。"}],
        "strategy": [{"title": "学习策略说明", "content": "3 题全对进入下一 Day。"}],
        "quiz": [_quiz(1), _quiz(2), _quiz(3)],
    }


def setup_users() -> None:
    """在副本里创建 A / B 两个用户并清掉残留数据。"""
    db = SessionLocal()
    from public_course_fixture import remove_public_days
    remove_public_days(db, (TARGET_DAY,))
    try:
        for uid in (USER_A, USER_B):
            for model in (AiLearningProgress, AiLearningGeneratedDay):
                db.query(model).filter(model.user_id == uid).delete(synchronize_session=False)
            db.query(User).filter(User.id == uid).delete(synchronize_session=False)
            db.add(
                User(
                    id=uid,
                    display_name=uid,
                    password_hash=hash_password("Test12345"),
                    is_active=True,
                )
            )
        # 两个用户都满分通过 Day 1-4 → current_day 均为 5
        for uid in (USER_A, USER_B):
            for d in range(1, TARGET_DAY):
                db.add(
                    AiLearningProgress(
                        user_id=uid,
                        day=d,
                        study_date="",
                        topic="t",
                        mastery_status="已掌握",
                        learned_points=[],
                        pending_route=[],
                        weak_points=[],
                        quiz_score=3,
                        quiz_total=3,
                        quiz_taken=True,
                    )
                )
        db.commit()
    finally:
        db.close()


def main() -> int:
    setup_users()
    db = SessionLocal()
    repo = AiLearningRepository(db)

    # 用桩替掉 LLM，避免测试依赖真实网络
    import app.services.ai_learning_service as svc

    original_complete_json = svc.complete_json
    svc.complete_json = lambda system, user_prompt, temperature=0.3, retries=1: stub_payload(
        TARGET_DAY
    )

    try:
        # ==================== 1. 越权写入私有资料不再泄漏（既有缺陷回归）====================
        print("\n--- 1. 用户私有资料不得出现在他人的 Day 课程里（既有缺陷回归）---")
        ai_learning_service.create_user_material(
            db, USER_A, "A 的 Day1 资料", "这是 A 独有的知识点 ZZGENISOLATIONA。"
        )
        a_view = repo.list_lesson_chunks(1, USER_A)
        b_view = repo.list_lesson_chunks(1, USER_B)
        check(
            "A 能在自己的 Day 1 课程里看到自己的私有资料",
            any("ZZGENISOLATIONA" in (c.content or "") for c in a_view),
            True,
            [c.title for c in a_view],
        )
        check(
            "B 的 Day 1 课程不含 A 的私有资料",
            not any("ZZGENISOLATIONA" in (c.content or "") for c in b_view),
            "无 A 的内容",
            [c.title for c in b_view],
        )

        # ==================== 2. 惰性生成只产出「待审」内容 ====================
        print("\n--- 2. 惰性生成后处于待审状态 ---")
        status = ai_learning_service.generate_day_content(db, USER_A, TARGET_DAY)["status"]
        check("A 触发按需生成后状态为待审", status == "pending_review", "pending_review", status)

        # ==================== 3. 待审内容不可学、不可出题 ====================
        print("\n--- 3. 待审内容对取课/取题/门控完全不可见 ---")
        check(
            "A 取课读不到待审内容",
            len(repo.list_lesson_chunks(TARGET_DAY, USER_A)) == 0,
            0,
            len(repo.list_lesson_chunks(TARGET_DAY, USER_A)),
        )
        check(
            "A 取题读不到待审题目",
            len(repo.get_quiz_questions(TARGET_DAY, USER_A)) == 0,
            0,
            len(repo.get_quiz_questions(TARGET_DAY, USER_A)),
        )
        check(
            "A 的「有内容的天」不含该天",
            TARGET_DAY not in repo.list_lesson_days(USER_A),
            f"不含 {TARGET_DAY}",
            repo.list_lesson_days(USER_A),
        )
        check(
            "A 的「有题目的天」不含该天",
            TARGET_DAY not in repo.list_question_days(USER_A),
            f"不含 {TARGET_DAY}",
            repo.list_question_days(USER_A),
        )

        # ==================== 4. 审核通过后本人可见 ====================
        print("\n--- 4. 审核通过后本人可见、可出题 ---")
        approved = ai_learning_service.approve_generated_day(db, USER_A, TARGET_DAY)
        check("审核返回 active", approved["status"] == "active", "active", approved["status"])
        check(
            "物化了 chunk",
            approved["materialized_chunks"] > 0,
            ">0",
            approved["materialized_chunks"],
        )
        check(
            "A 现在能取到课",
            len(repo.list_lesson_chunks(TARGET_DAY, USER_A)) > 0,
            ">0",
            len(repo.list_lesson_chunks(TARGET_DAY, USER_A)),
        )
        check(
            "A 现在能取到题",
            len(repo.get_quiz_questions(TARGET_DAY, USER_A)) == 3,
            3,
            len(repo.get_quiz_questions(TARGET_DAY, USER_A)),
        )
        check(
            "A 的「有题目的天」含该天",
            TARGET_DAY in repo.list_question_days(USER_A),
            f"含 {TARGET_DAY}",
            repo.list_question_days(USER_A),
        )

        # ==================== 5. ★ 跨用户隔离（本测试的核心）====================
        print("\n--- 5. ★ A 生成的 Day 对 B 完全不可见 ---")
        check(
            "B 取课读不到 A 生成的内容",
            len(repo.list_lesson_chunks(TARGET_DAY, USER_B)) == 0,
            0,
            len(repo.list_lesson_chunks(TARGET_DAY, USER_B)),
        )
        check(
            "B 取题读不到 A 生成的题目",
            len(repo.get_quiz_questions(TARGET_DAY, USER_B)) == 0,
            0,
            len(repo.get_quiz_questions(TARGET_DAY, USER_B)),
        )
        check(
            "B 的「有内容的天」不含该天",
            TARGET_DAY not in repo.list_lesson_days(USER_B),
            f"不含 {TARGET_DAY}",
            repo.list_lesson_days(USER_B),
        )
        check(
            "B 的「有题目的天」不含该天",
            TARGET_DAY not in repo.list_question_days(USER_B),
            f"不含 {TARGET_DAY}",
            repo.list_question_days(USER_B),
        )

        a_chunk_ids = [c.id for c in repo.list_lesson_chunks(TARGET_DAY, USER_A)]
        check(
            "B 用 A 的 chunk_id 直取一律取不到",
            all(repo.get_chunk(cid, USER_B) is None for cid in a_chunk_ids),
            "全部 None",
            [repo.get_chunk(cid, USER_B) for cid in a_chunk_ids],
        )

        # ==================== 6. 已生效后再次审核被拒、且不会产生重复卡片 ====================
        print("\n--- 6. 已生效后再次审核被拒（409）且不产生重复卡片 ---")
        count_before = len(repo.list_lesson_chunks(TARGET_DAY, USER_A))
        try:
            ai_learning_service.approve_generated_day(db, USER_A, TARGET_DAY)
            check("已生效后重复审核被拒", False, "GenerationError", "未抛错")
        except GenerationError as e:
            check("已生效后重复审核被拒（409）", e.status_code == 409, 409, e.status_code)
        count_after = len(repo.list_lesson_chunks(TARGET_DAY, USER_A))
        check("重复审核后条数不变", count_before == count_after, count_before, count_after)

        # ==================== 7. 弃用后本人也不可见 ====================
        print("\n--- 7. 弃用后撤下内容且不自动重生 ---")
        rejected = ai_learning_service.reject_generated_day(db, USER_A, TARGET_DAY)
        check("弃用返回 rejected", rejected["status"] == "rejected", "rejected", rejected["status"])
        check(
            "弃用后 A 也读不到内容",
            len(repo.list_lesson_chunks(TARGET_DAY, USER_A)) == 0,
            0,
            len(repo.list_lesson_chunks(TARGET_DAY, USER_A)),
        )
        # ★ 只读状态不会被自动改动:除用户显式点「重新生成」外没有任何路径会重生
        status_after = ai_learning_service.get_generation_status(db, USER_A, TARGET_DAY)
        check(
            "弃用后状态保持 rejected（无自动重生）",
            status_after == "rejected",
            "rejected",
            status_after,
        )

        # ==================== 8. B 独立生成自己的 Day（内容不串）====================
        print("\n--- 8. B 独立生成自己的 Day,与 A 互不干扰 ---")
        svc.complete_json = lambda system, user_prompt, temperature=0.3, retries=1: stub_payload(
            TARGET_DAY
        )
        b_status = ai_learning_service.generate_day_content(db, USER_B, TARGET_DAY)["status"]
        check("B 也能生成自己的待审内容", b_status == "pending_review", "pending_review", b_status)
        ai_learning_service.approve_generated_day(db, USER_B, TARGET_DAY)

        b_rows = repo.list_lesson_chunks(TARGET_DAY, USER_B)
        a_rows = repo.list_lesson_chunks(TARGET_DAY, USER_A)
        check(
            "B 的 chunk 归属 B",
            all(r.owner_user_id == USER_B for r in b_rows),
            USER_B,
            sorted({r.owner_user_id for r in b_rows}),
        )
        check(
            "A 弃用后其内容不复存在（A 该天为空）",
            len(a_rows) == 0,
            0,
            len(a_rows),
        )
        check(
            "A 与 B 的 chunk id 互不重叠",
            not ({r.id for r in a_rows} & {r.id for r in b_rows}),
            "无交集",
            sorted({r.id for r in a_rows} & {r.id for r in b_rows}),
        )

        # ==================== 9. 生成物 anchor 前缀不污染用户自建资料 ====================
        print("\n--- 9. 生成物与用户自建资料的 anchor 前缀可区分 ---")
        check(
            "B 的生成物 anchor 均以 gen: 开头",
            all((r.anchor or "").startswith("gen:") for r in b_rows),
            "全部 gen: 前缀",
            [r.anchor for r in b_rows],
        )
        material_rows = [c for c in repo.list_lesson_chunks(1, USER_A) if c.origin == "user"]
        check(
            "用户自建资料仍为 user: 前缀（不会被晋升 CLI 误伤）",
            all((c.anchor or "").startswith("user:") for c in material_rows),
            "全部 user: 前缀",
            [c.anchor for c in material_rows],
        )

    finally:
        svc.complete_json = original_complete_json
        db.close()

    print("\n" + "=" * 60)
    if failures:
        print(f"[FAILED] {len(failures)} 项未通过：")
        for f in failures:
            print(f"  - {f}")
        return 1
    print("[OK] 按需生成隔离测试全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
