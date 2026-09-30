"""
按需生成 Day 的状态机、并发保护与审核前置条件回归测试。

覆盖（含审核意见中修正的几条）：
1. 正常流转 missing → generating → pending_review → active；
2. **取课/取题是只读的**，不触发生成（审核意见 #2）；
3. 生成中重复调用**不重复付费**调 LLM；
4. ``generating`` 超时（崩溃残留）可被接管重试；
5. **待审态点「重新生成」会真正重新生成**（审核意见 #1）；
6. ``failed`` / ``rejected`` 也可重新生成；
7. 生成内容不合法时记 ``failed`` **并清空旧稿**（审核意见 #4）；
8. ``approve`` **只接受 pending_review**，其它状态 409（审核意见 #4）；
9. 非「当前待学日」不触发生成；平台已覆盖的天不生成；
10. 重新生成会撤下已物化的旧内容，状态口径不并存；
11. approve 后为 knowledge / review 卡补**间隔复习**行；
12. Day 25 边界。

在**数据库副本**上运行，绝不触碰 backend/exam_agent.db 真实数据。

运行：
    cd backend && python tests/test_generated_day_flow.py
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
from datetime import datetime, timedelta

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND_DIR)

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, ValueError):
    pass

SRC_DB = os.path.join(BACKEND_DIR, "exam_agent.db")
if not os.path.exists(SRC_DB):
    print(f"SKIP: 找不到源数据库 {SRC_DB}（需先执行 python -m scripts.ingest_ai_learning）")
    sys.exit(0)

_TMP_DIR = tempfile.mkdtemp(prefix="exam_agent_gen_flow_")
_TEST_DB = os.path.join(_TMP_DIR, "exam_agent.db")
shutil.copy2(SRC_DB, _TEST_DB)
os.environ["DATABASE_URL"] = "sqlite:///" + _TEST_DB.replace("\\", "/")
os.environ["APP_ENV"] = "production"
os.environ.setdefault("AUTH_SECRET_KEY", "generation-flow-test-secret")

from app.core.database import Base, SessionLocal, engine  # noqa: E402
from app.core.database import align_public_course_schema  # noqa: E402

align_public_course_schema()
from app.models import AiLearningProgress, User  # noqa: E402
from app.models.ai_learning_generated_day import (  # noqa: E402
    STATUS_FAILED,
    STATUS_GENERATING,
    STATUS_PENDING_REVIEW,
    AiLearningGeneratedDay,
)
from app.repositories.ai_learning_repository import AiLearningRepository  # noqa: E402
from app.services.ai_learning_generation_constants import (  # noqa: E402
    GENERATING_TIMEOUT_SECONDS,
)
from app.services.ai_learning_service import (  # noqa: E402
    DayLockedError,
    GenerationError,
    ai_learning_service,
)
from app.services.security import hash_password  # noqa: E402

Base.metadata.create_all(bind=engine)

failures: list[str] = []
USER = "gen_flow_user"

# LLM 桩调用计数器
llm_calls = {"n": 0}


def check(name: str, condition, expected=None, actual=None) -> None:
    """记录一条断言结果。"""
    if condition:
        print(f"  [PASS] {name}")
    else:
        detail = "" if expected is None else f" 期望={expected!r} 实际={actual!r}"
        print(f"  [FAIL] {name}{detail}")
        failures.append(name)


def payload(day: int) -> dict:
    """一份结构合法的桩数据。"""
    kp = {
        "title": "知识点：状态机测试",
        "content_markdown": "用于状态机测试的正文内容。" * 40,
        "sub_types": ["concept"],
        "tags": ["flow"],
    }
    item = {
        "question": "题干",
        "options": [{"key": k, "text": f"选项{k}"} for k in "ABCD"],
        "answer": "A",
        "explanation": "解析",
    }
    return {
        "day": day,
        "topic": "状态机测试",
        "stage": "测试",
        "difficulty": "★☆☆",
        "review": [{"title": "速查卡", "content": "要点。"}],
        "knowledge": [kp, kp, kp],
        "exercise": [{"title": "练习目标", "content": "任务。"}],
        "strategy": [{"title": "学习策略说明", "content": "3 题全对。"}],
        "quiz": [item, item, item],
    }


def set_passed(db, day_from: int, day_to: int) -> None:
    """把 [day_from, day_to] 置为满分通过。"""
    for d in range(day_from, day_to + 1):
        row = (
            db.query(AiLearningProgress)
            .filter(AiLearningProgress.user_id == USER, AiLearningProgress.day == d)
            .first()
        )
        if row is None:
            db.add(
                AiLearningProgress(
                    user_id=USER,
                    day=d,
                    study_date="",
                    topic="t",
                    mastery_status="已掌握",
                    learned_points=[],
                    pending_route=[],
                    weak_points=[],
                )
            )
            db.flush()
            row = (
                db.query(AiLearningProgress)
                .filter(AiLearningProgress.user_id == USER, AiLearningProgress.day == d)
                .first()
            )
        row.quiz_score = 3
        row.quiz_total = 3
        row.quiz_taken = True
    db.commit()


def reset_day(db, day: int) -> None:
    """清掉某天的生成记录与已物化 chunk。

    ★ ``synchronize_session=False`` 的批量删除不会同步会话内的对象缓存,
    因此删除后必须 ``expunge_all()``——否则接下来插入同主键的新行时,
    SQLAlchemy 会因为 identity map 里还留着已删除的旧对象而告警。
    """
    repo = AiLearningRepository(db)
    repo.delete_generated_chunks(USER, day)
    db.query(AiLearningGeneratedDay).filter(
        AiLearningGeneratedDay.user_id == USER, AiLearningGeneratedDay.day == day
    ).delete(synchronize_session=False)
    db.commit()
    db.expunge_all()


def main() -> int:
    db = SessionLocal()
    from public_course_fixture import remove_public_days
    remove_public_days(db, (5, 6, 25))
    repo = AiLearningRepository(db)

    db.query(AiLearningProgress).filter(AiLearningProgress.user_id == USER).delete(
        synchronize_session=False
    )
    for d in (5, 6, 25):
        reset_day(db, d)
    db.query(User).filter(User.id == USER).delete(synchronize_session=False)
    db.add(
        User(
            id=USER,
            display_name=USER,
            password_hash=hash_password("Test12345"),
            is_active=True,
        )
    )
    db.commit()

    import app.services.ai_learning_service as svc

    original = svc.complete_json

    def good(system, user_prompt, temperature=0.3, retries=1):
        llm_calls["n"] += 1
        return payload(5)

    svc.complete_json = good

    try:
        set_passed(db, 1, 4)  # current_day = 5

        # ==================== 1. 正常流转 ====================
        print("\n--- 1. missing → pending_review → active ---")
        check(
            "起始状态为 missing",
            ai_learning_service.get_generation_status(db, USER, 5) == "missing",
            "missing",
            ai_learning_service.get_generation_status(db, USER, 5),
        )
        before = llm_calls["n"]
        result = ai_learning_service.generate_day_content(db, USER, 5)
        check(
            "显式生成后为待审",
            result["status"] == STATUS_PENDING_REVIEW,
            STATUS_PENDING_REVIEW,
            result["status"],
        )
        check("调用了 1 次 LLM", llm_calls["n"] - before == 1, 1, llm_calls["n"] - before)
        check(
            "只读状态接口同步可见待审",
            ai_learning_service.get_generation_status(db, USER, 5) == STATUS_PENDING_REVIEW,
            STATUS_PENDING_REVIEW,
            ai_learning_service.get_generation_status(db, USER, 5),
        )

        # ==================== 2. ★ 取课/取题是只读的（审核意见 #2）====================
        print("\n--- 2. ★ 取课/取题不触发任何生成 ---")
        reset_day(db, 5)  # 回到「无记录、无内容」
        before = llm_calls["n"]
        lesson = ai_learning_service.get_lesson(db, USER, 5)
        quiz = ai_learning_service.get_quiz(db, USER, 5)
        check(
            "取课返回 missing 状态而非触发生成",
            lesson["generation_status"] == "missing",
            "missing",
            lesson["generation_status"],
        )
        check(
            "取题返回 missing 状态而非触发生成",
            quiz["generation_status"] == "missing",
            "missing",
            quiz["generation_status"],
        )
        check("取课/取题未调用 LLM", llm_calls["n"] == before, before, llm_calls["n"])
        check(
            "未产生生成记录",
            repo.get_generated_day(USER, 5) is None,
            None,
            repo.get_generated_day(USER, 5),
        )

        # ==================== 2b. run_llm=False 只占位，continue 才调 LLM ====================
        print("\n--- 2b. POST generate 异步占位 ---")
        before = llm_calls["n"]
        claimed = ai_learning_service.generate_day_content(db, USER, 5, run_llm=False)
        check(
            "占位返回 generating",
            claimed["status"] == STATUS_GENERATING,
            STATUS_GENERATING,
            claimed["status"],
        )
        check("占位 accepted=True", claimed.get("accepted") is True, True, claimed.get("accepted"))
        check("占位不调 LLM", llm_calls["n"] == before, before, llm_calls["n"])
        continued = ai_learning_service.continue_day_generation(db, USER, 5)
        check(
            "后台续跑后待审",
            continued == STATUS_PENDING_REVIEW,
            STATUS_PENDING_REVIEW,
            continued,
        )
        check("续跑调用 1 次 LLM", llm_calls["n"] - before == 1, 1, llm_calls["n"] - before)
        reset_day(db, 5)

        # ==================== 3. 生成中（未超时）不重复生成 ====================
        print("\n--- 3. generating 未超时不重复生成 ---")
        ai_learning_service.generate_day_content(db, USER, 5)
        row = repo.get_generated_day(USER, 5)
        row.status = STATUS_GENERATING
        row.generating_started_at = datetime.utcnow()
        db.commit()
        before = llm_calls["n"]
        busy = ai_learning_service.generate_day_content(db, USER, 5)
        check(
            "返回 generating（不报错）", busy["status"] == STATUS_GENERATING, STATUS_GENERATING, busy
        )
        check("未重复调用 LLM", llm_calls["n"] == before, before, llm_calls["n"])

        # ==================== 4. generating 超时可接管 ====================
        print("\n--- 4. generating 超时被接管重试 ---")
        row = repo.get_generated_day(USER, 5)
        # 超时阈值必须大于一次生成的最长耗时（2×120s），否则正常生成会被接管
        check(
            "接管阈值 > 2×LLM read 超时（120s）",
            GENERATING_TIMEOUT_SECONDS > 240,
            ">240",
            GENERATING_TIMEOUT_SECONDS,
        )
        row.generating_started_at = datetime.utcnow() - timedelta(
            seconds=GENERATING_TIMEOUT_SECONDS + 60
        )
        db.commit()
        before = llm_calls["n"]
        taken = ai_learning_service.generate_day_content(db, USER, 5)
        check(
            "超时后可接管",
            taken["status"] == STATUS_PENDING_REVIEW,
            STATUS_PENDING_REVIEW,
            taken["status"],
        )
        check("接管时重新调用 LLM", llm_calls["n"] - before == 1, 1, llm_calls["n"] - before)

        # ==================== 5. ★ 待审态「重新生成」真的重新生成（审核意见 #1）====================
        print("\n--- 5. ★ 待审态点重新生成 → 真正再调 LLM ---")
        check(
            "前置条件：当前处于待审",
            repo.get_generated_day(USER, 5).status == STATUS_PENDING_REVIEW,
            STATUS_PENDING_REVIEW,
            repo.get_generated_day(USER, 5).status,
        )
        before = llm_calls["n"]
        regen = ai_learning_service.generate_day_content(db, USER, 5)
        check(
            "重新生成后仍为待审",
            regen["status"] == STATUS_PENDING_REVIEW,
            STATUS_PENDING_REVIEW,
            regen["status"],
        )
        check(
            "★ 确实再次调用了 LLM（旧实现是空操作）",
            llm_calls["n"] - before == 1,
            1,
            llm_calls["n"] - before,
        )

        # ==================== 6. failed 可重试 ====================
        print("\n--- 6. failed 状态可重新生成 ---")
        row = repo.get_generated_day(USER, 5)
        row.status = STATUS_FAILED
        row.error_message = "上次失败"
        db.commit()
        before = llm_calls["n"]
        retried = ai_learning_service.generate_day_content(db, USER, 5)
        check(
            "失败后可重新生成",
            retried["status"] == STATUS_PENDING_REVIEW,
            STATUS_PENDING_REVIEW,
            retried["status"],
        )
        check("重试调用了 LLM", llm_calls["n"] - before == 1, 1, llm_calls["n"] - before)
        check(
            "重试成功后清空失败原因",
            (repo.get_generated_day(USER, 5).error_message or "") == "",
            "",
            repo.get_generated_day(USER, 5).error_message,
        )

        # ==================== 7. 内容不合法 → failed 且清空旧稿 ====================
        print("\n--- 7. ★ 内容不合法记为 failed 并清空旧稿（审核意见 #4）---")
        # 先造出「一份成功的待审稿」，再让它重新生成失败
        reset_day(db, 5)
        svc.complete_json = good
        ai_learning_service.generate_day_content(db, USER, 5)
        check(
            "前置条件：已有一份待审稿",
            bool(repo.get_generated_day(USER, 5).content_json),
            "非空",
            bool(repo.get_generated_day(USER, 5).content_json),
        )
        # 换成串天的非法输出 → 校验失败
        svc.complete_json = lambda system, user_prompt, temperature=0.3, retries=1: payload(6)
        bad = ai_learning_service.generate_day_content(db, USER, 5)
        check("串天内容被判失败", bad["status"] == STATUS_FAILED, STATUS_FAILED, bad["status"])
        record = repo.get_generated_day(USER, 5)
        check(
            "保留了失败原因",
            "不一致" in (record.error_message or ""),
            "含『不一致』",
            record.error_message,
        )
        check(
            "★ 失败后旧稿已被清空",
            not record.content_json and not record.quiz,
            "content_json/quiz 均为空",
            (bool(record.content_json), bool(record.quiz)),
        )
        check("失败后没有可学内容", not repo.list_generated_chunks(USER, 5))

        # ==================== 8. ★ approve 只接受 pending_review ====================
        print("\n--- 8. ★ approve 仅接受 pending_review（审核意见 #4）---")
        for state in (STATUS_FAILED, STATUS_GENERATING):
            row = repo.get_generated_day(USER, 5)
            row.status = state
            row.content_json = {"review": [], "knowledge": [], "exercise": [], "strategy": []}
            row.quiz = [{"question": "x", "options": [], "answer": "A", "explanation": "y"}]
            db.commit()
            try:
                ai_learning_service.approve_generated_day(db, USER, 5)
                check(f"{state} 态 approve 被拒绝", False, "GenerationError", "未抛错")
            except GenerationError as e:
                check(f"{state} 态 approve 被拒绝（{e.status_code}）", e.status_code == 409, 409, e.status_code)

        # ==================== 9. 非当前待学日不触发生成 ====================
        print("\n--- 9. 回看/超前不触发生成 ---")
        reset_day(db, 5)
        before = llm_calls["n"]
        # 超前于 current_day：显式接口按未解锁处理（404），且不烧钱
        try:
            ai_learning_service.generate_day_content(db, USER, 6)
            check("超前于 current_day 被拒绝", False, "DayLockedError", "未抛错")
        except DayLockedError as e:
            check("超前于 current_day 抛 DayLockedError（API 转 404）", True)
            print(f"         ↳ {e}")
        check("未调用 LLM", llm_calls["n"] == before, before, llm_calls["n"])

        platform = ai_learning_service.generate_day_content(db, USER, 3)
        check("平台已覆盖的天返回 active", platform["status"] == "active", "active", platform)
        check("同样未调用 LLM", llm_calls["n"] == before, before, llm_calls["n"])

        # ==================== 10. 重新生成撤下旧内容 ====================
        print("\n--- 10. 重新生成撤下已物化的旧内容 ---")
        reset_day(db, 5)
        svc.complete_json = good
        ai_learning_service.generate_day_content(db, USER, 5)
        ai_learning_service.approve_generated_day(db, USER, 5)
        check(
            "前置条件：已生效且有内容",
            len(repo.list_generated_chunks(USER, 5)) > 0,
            ">0",
            len(repo.list_generated_chunks(USER, 5)),
        )
        again = ai_learning_service.generate_day_content(db, USER, 5)
        check(
            "重新生成后回到待审",
            again["status"] == STATUS_PENDING_REVIEW,
            STATUS_PENDING_REVIEW,
            again["status"],
        )
        check(
            "★ 旧内容已撤下（不并存）",
            len(repo.list_generated_chunks(USER, 5)) == 0,
            0,
            len(repo.list_generated_chunks(USER, 5)),
        )

        # ==================== 11. ★ approve 后补间隔复习行 ====================
        print("\n--- 11. ★ approve 后 knowledge/review 卡进入间隔复习 ---")
        approved = ai_learning_service.approve_generated_day(db, USER, 5)
        check("确认生效成功", approved["status"] == "active", "active", approved["status"])
        chunks = repo.list_generated_chunks(USER, 5)
        by_type: dict[str, list] = {}
        for c in chunks:
            by_type.setdefault(c.section_type, []).append(c)
        check(
            "knowledge 卡已建复习行",
            all(repo.get_review(c.id, user_id=USER) is not None for c in by_type["knowledge"]),
            "全部有复习行",
            [repo.get_review(c.id, user_id=USER) is not None for c in by_type["knowledge"]],
        )
        check(
            "review 卡已建复习行",
            all(repo.get_review(c.id, user_id=USER) is not None for c in by_type["review"]),
            "全部有复习行",
            [repo.get_review(c.id, user_id=USER) is not None for c in by_type["review"]],
        )
        check(
            "exercise / strategy / question 不进复习",
            all(
                repo.get_review(c.id, user_id=USER) is None
                for t in ("exercise", "strategy", "question")
                for c in by_type.get(t, [])
            ),
            "均无复习行",
            [
                repo.get_review(c.id, user_id=USER) is not None
                for t in ("exercise", "strategy", "question")
                for c in by_type.get(t, [])
            ],
        )
        due_reviews = ai_learning_service.list_due_reviews(db, USER)
        check(
            "复习列表口径可用（新增行已入库）",
            repo.count_reviews(user_id=USER)["total"] > 0,
            ">0",
            repo.count_reviews(user_id=USER)["total"],
        )

        # ==================== 12. Day 25 边界 ====================
        print("\n--- 12. Day 25 边界 ---")
        reset_day(db, 25)
        set_passed(db, 1, 24)  # current_day = 25
        svc.complete_json = lambda system, user_prompt, temperature=0.3, retries=1: payload(25)
        d25 = ai_learning_service.generate_day_content(db, USER, 25)
        check("Day 25 可生成", d25["status"] == STATUS_PENDING_REVIEW, STATUS_PENDING_REVIEW, d25)
        ai_learning_service.approve_generated_day(db, USER, 25)
        set_passed(db, 25, 25)
        check(
            "全部通过后 current_day 停在 25",
            ai_learning_service.derive_unlock(db, USER)[1] == 25,
            25,
            ai_learning_service.derive_unlock(db, USER)[1],
        )

    finally:
        svc.complete_json = original
        db.close()

    print("\n" + "=" * 60)
    if failures:
        print(f"[FAILED] {len(failures)} 项未通过：")
        for f in failures:
            print(f"  - {f}")
        return 1
    print("[OK] 按需生成状态机测试全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
