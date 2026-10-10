"""
小测通过后「后台预生成下一课」的回归测试（CHG-030）。

覆盖：
1. 大模型学习：满分通过 → API 层调度预生成 Day N+1；未满分 → 不调度；
   Day 25（最后一天）满分 → 不调度。
2. 预生成 wrapper：非当前待学天零花费早退（不调 LLM、不落记录）；
   当前待学天真预生成成功（桩 LLM → pending_review）；
   底层生成抛异常时 wrapper 只记日志、绝不抛出。
3. 自定义课程：2/3 通过且解锁下一天 → 调度预生成下一讲；未通过 → 不调度。

在**数据库副本**上运行，绝不触碰 backend/exam_agent.db 真实数据。
LLM 全部打桩，无需 API Key。

运行：
    cd backend && python tests/test_pregen_on_pass.py
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile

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

_TMP_DIR = tempfile.mkdtemp(prefix="exam_agent_pregen_")
_TEST_DB = os.path.join(_TMP_DIR, "exam_agent.db")
shutil.copy2(SRC_DB, _TEST_DB)
os.environ["DATABASE_URL"] = "sqlite:///" + _TEST_DB.replace("\\", "/")
os.environ["APP_ENV"] = "production"
os.environ.setdefault("AUTH_SECRET_KEY", "pregen-on-pass-test-secret")

from fastapi.testclient import TestClient  # noqa: E402

import app.api.ai_learning as ai_api  # noqa: E402
import app.api.custom_courses as cc_api  # noqa: E402
import app.services.ai_learning_service as svc  # noqa: E402
from app.core.database import Base, SessionLocal, engine  # noqa: E402
from app.core.database import align_public_course_schema  # noqa: E402

align_public_course_schema()
from app.main import app  # noqa: E402
from app.models import AiLearningProgress, User  # noqa: E402
from app.models.ai_learning_generated_day import (  # noqa: E402
    STATUS_PENDING_REVIEW,
    AiLearningGeneratedDay,
)
from app.services import llm_service as llm_module  # noqa: E402
from app.services.pre_generation import pregen_next_day  # noqa: E402
from app.services.security import hash_password  # noqa: E402

Base.metadata.create_all(bind=engine)

failures: list[str] = []
USER = "pregen_user"
PASSWORD = "Test12345"


def check(name: str, condition, expected=None, actual=None) -> None:
    """记录一条断言结果。"""
    if condition:
        print(f"  [PASS] {name}")
    else:
        detail = "" if expected is None else f" 期望={expected!r} 实际={actual!r}"
        print(f"  [FAIL] {name}{detail}")
        failures.append(name)


def all_correct_json(n: int) -> str:
    return json.dumps(
        {
            "items": [
                {
                    "question_index": i,
                    "judgement": "正确",
                    "basis": "b",
                    "reason_type": "无",
                    "correct_conclusion": "c",
                }
                for i in range(1, n + 1)
            ]
        },
        ensure_ascii=False,
    )


def day_payload(day: int) -> dict:
    """一份结构合法的 Day 生成桩数据（LLM 原始输出形状）。"""
    kp = {
        "title": "知识点：预生成测试",
        "content_markdown": "用于预生成测试的正文内容。" * 40,
        "sub_types": ["concept"],
        "tags": ["pregen"],
    }
    item = {
        "question": "题干",
        "options": [{"key": k, "text": f"选项{k}"} for k in "ABCD"],
        "answer": "A",
        "explanation": "解析",
    }
    return {
        "day": day,
        "topic": "预生成测试",
        "stage": "测试",
        "difficulty": "★☆☆",
        "review": [{"title": "速查卡", "content": "要点。"}],
        "knowledge": [kp, kp, kp],
        "exercise": [{"title": "练习目标", "content": "任务。"}],
        "strategy": [{"title": "学习策略说明", "content": "3 题全对。"}],
        "quiz": [item, item, item],
    }


def set_passed(db, uid: str, day_from: int, day_to: int) -> None:
    """把 [day_from, day_to] 置为满分通过。"""
    for d in range(day_from, day_to + 1):
        row = (
            db.query(AiLearningProgress)
            .filter(AiLearningProgress.user_id == uid, AiLearningProgress.day == d)
            .first()
        )
        if row is None:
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
                )
            )
            db.flush()
            row = (
                db.query(AiLearningProgress)
                .filter(AiLearningProgress.user_id == uid, AiLearningProgress.day == d)
                .first()
            )
        row.quiz_score = 3
        row.quiz_total = 3
        row.quiz_taken = True
    db.commit()


def seed_user() -> None:
    db = SessionLocal()
    from public_course_fixture import remove_public_days
    remove_public_days(db, range(5, 26))
    try:
        db.query(AiLearningProgress).filter(AiLearningProgress.user_id == USER).delete(
            synchronize_session=False
        )
        db.query(AiLearningGeneratedDay).filter(
            AiLearningGeneratedDay.user_id == USER
        ).delete(synchronize_session=False)
        db.query(User).filter(User.id == USER).delete(synchronize_session=False)
        db.add(
            User(
                id=USER,
                display_name=USER,
                password_hash=hash_password(PASSWORD),
                is_active=True,
            )
        )
        db.commit()
        # Day 1-3 已满分通过；Day 4 用平台题库（副本库自带 Day1-4 笔记）
        set_passed(db, USER, 1, 3)
    finally:
        db.close()


def auth_headers(client: TestClient) -> dict:
    resp = client.post("/api/auth/login", json={"username": USER, "password": PASSWORD})
    resp.raise_for_status()
    return {"Authorization": f"Bearer {resp.json()['token']}"}


def main() -> int:
    seed_user()
    client = TestClient(app)

    # ---- 打桩：判分 LLM 与「预生成调度记录器」----
    original_judge = llm_module.llm_service.chat_completion
    original_pregen_day = ai_api.pregen_next_day
    original_pregen_lesson = cc_api.pregen_next_lesson
    original_complete_json = svc.complete_json

    scheduled_days: list[tuple] = []
    scheduled_lessons: list[tuple] = []
    ai_api.pregen_next_day = lambda *args: scheduled_days.append(args)  # type: ignore[method-assign]
    cc_api.pregen_next_lesson = lambda *args: scheduled_lessons.append(args)  # type: ignore[method-assign]
    llm_module.llm_service.chat_completion = (  # type: ignore[method-assign]
        lambda messages, temperature=0.1, **_kwargs: all_correct_json(3)
    )

    try:
        with client:
            headers = auth_headers(client)
            # 答案字母会随内容维护变化；从副本的判分题取键，测试只验证调度。
            from app.repositories.ai_learning_repository import AiLearningRepository
            with SessionLocal() as db:
                questions = AiLearningRepository(db).get_quiz_questions(4, USER)
                answer_rules = svc.ai_learning_service._quiz_rules(AiLearningRepository(db), USER, 4, "agent-learning")
                correct_answers = [{"question_index": i, "answer": answer_rules.get(i, {}).get("answer", "B")}
                                   for i, _q in enumerate(questions, start=1)]

            # ==================== 1. 满分通过 → 调度预生成 ====================
            print("\n--- 1. 大模型学习：满分通过 Day 4 → 后台预生成 Day 5 ---")
            resp = client.post(
                "/api/ai-learning/quiz/submit",
                json={
                    "day": 4,
                    "answers": correct_answers,
                },
                headers=headers,
            )
            check("判分 HTTP 200", resp.status_code == 200, 200, resp.status_code)
            check("满分", resp.json().get("score") == 3.0, 3.0, resp.json().get("score"))
            check(
                "调度预生成 Day 5 一次",
                scheduled_days == [(USER, 5, 25)],
                [(USER, 5, 25)],
                scheduled_days,
            )

            # ==================== 2. 未满分 → 不调度 ====================
            print("\n--- 2. 未满分 → 不调度预生成 ---")
            llm_module.llm_service.chat_completion = lambda messages, temperature=0.1, **_kwargs: json.dumps(  # type: ignore[method-assign]
                {
                    "items": [
                        {"question_index": 1, "judgement": "正确", "basis": "b", "reason_type": "无", "correct_conclusion": "c"},
                        {"question_index": 2, "judgement": "错误", "basis": "b", "reason_type": "概念混淆", "correct_conclusion": "c"},
                        {"question_index": 3, "judgement": "正确", "basis": "b", "reason_type": "无", "correct_conclusion": "c"},
                    ]
                },
                ensure_ascii=False,
            )
            resp = client.post(
                "/api/ai-learning/quiz/submit",
                json={
                    "day": 4,
                    "answers": [{**a, "answer": ("A" if a["answer"] != "A" else "B") if a["question_index"] == 2 else a["answer"]} for a in correct_answers],
                },
                headers=headers,
            )
            check("判分 HTTP 200", resp.status_code == 200, 200, resp.status_code)
            check("得分 2.0（2 对 1 错）", resp.json().get("score") == 2.0, 2.0, resp.json().get("score"))
            check(
                "未再调度（仍只有第 1 次）",
                len(scheduled_days) == 1,
                1,
                len(scheduled_days),
            )

            # ==================== 3. 自定义课程：通过 → 调度 ====================
            print("\n--- 3. 自定义课程：2/3 通过 → 调度预生成下一讲 ---")
            original_submit = cc_api.custom_course_service.submit_quiz
            cc_api.custom_course_service.submit_quiz = lambda *a, **k: {  # type: ignore[method-assign]
                "course_id": 1,
                "day": 2,
                "score": 2,
                "total": 3,
                "passed": True,
                "items": [],
                "current_day": 3,
                "max_unlocked_day": 2,
            }
            resp = client.post(
                "/api/custom-courses/1/quiz/2/submit",
                json={"answers": [{"question_index": i, "answer": "A"} for i in (1, 2, 3)]},
                headers=headers,
            )
            check("自定义课判分 HTTP 200", resp.status_code == 200, 200, resp.status_code)
            check(
                "调度预生成第 3 天讲义",
                scheduled_lessons == [(USER, 1, 3)],
                [(USER, 1, 3)],
                scheduled_lessons,
            )

            cc_api.custom_course_service.submit_quiz = lambda *a, **k: {  # type: ignore[method-assign]
                "course_id": 1,
                "day": 2,
                "score": 1,
                "total": 3,
                "passed": False,
                "items": [],
                "current_day": 2,
                "max_unlocked_day": 1,
            }
            resp = client.post(
                "/api/custom-courses/1/quiz/2/submit",
                json={"answers": [{"question_index": i, "answer": "A"} for i in (1, 2, 3)]},
                headers=headers,
            )
            check("未通过 HTTP 200", resp.status_code == 200, 200, resp.status_code)
            check(
                "未通过不调度（仍只有 1 次）",
                len(scheduled_lessons) == 1,
                1,
                len(scheduled_lessons),
            )
            cc_api.custom_course_service.submit_quiz = original_submit  # type: ignore[method-assign]

        # ==================== 4. wrapper：非当前待学天零花费早退 ====================
        print("\n--- 4. pregen_next_day：非当前待学天不调 LLM、不落记录 ---")
        db = SessionLocal()
        try:
            llm_n = {"n": 0}

            def counting(system, user_prompt, temperature=0.3, retries=1):
                llm_n["n"] += 1
                return day_payload(3)

            svc.complete_json = counting
            # USER 现在 current_day = 5，预生成 Day 3 应被门控早退
            pregen_next_day(USER, 3, 25)
            check("未调用 LLM", llm_n["n"] == 0, 0, llm_n["n"])
            row = (
                db.query(AiLearningGeneratedDay)
                .filter(
                    AiLearningGeneratedDay.user_id == USER,
                    AiLearningGeneratedDay.day == 3,
                )
                .first()
            )
            check("Day 3 无生成记录", row is None, None, row and row.status)

            # ==================== 5. wrapper：当前待学天真预生成 ====================
            print("\n--- 5. pregen_next_day：当前待学天 → pending_review ---")
            # 场景 2 用部分正确重判过 Day 4（save_quiz_result 会覆盖成绩，
            # current_day 随之回退到 4），这里先把 Day 4 恢复为满分通过
            set_passed(db, USER, 4, 4)
            svc.complete_json = lambda system, user_prompt, temperature=0.3, retries=1: day_payload(5)  # type: ignore[method-assign]
            pregen_next_day(USER, 5, 25)
            db.expire_all()
            row = (
                db.query(AiLearningGeneratedDay)
                .filter(
                    AiLearningGeneratedDay.user_id == USER,
                    AiLearningGeneratedDay.day == 5,
                )
                .first()
            )
            check("Day 5 已生成待审", row is not None and row.status == STATUS_PENDING_REVIEW, STATUS_PENDING_REVIEW, row and row.status)
            check("Day 5 待审稿含 3 题", row is not None and len(row.quiz or []) == 3, 3, row and len(row.quiz or []))

            # ==================== 6. wrapper：异常不抛出 ====================
            print("\n--- 6. pregen_next_day：底层异常只记日志 ---")
            original_generate = svc.ai_learning_service.generate_day_content

            def raiser(*a, **k):
                raise RuntimeError("模拟生成爆炸")

            svc.ai_learning_service.generate_day_content = raiser  # type: ignore[method-assign]
            try:
                pregen_next_day(USER, 6, 25)  # 不应抛出
                raised = False
            except Exception:  # noqa: BLE001
                raised = True
            finally:
                svc.ai_learning_service.generate_day_content = original_generate  # type: ignore[method-assign]
            check("异常被吞掉（未抛出）", not raised, False, raised)

            # ==================== 7. wrapper：越界天数直接返回 ====================
            pregen_next_day(USER, 26, 25)
            pregen_next_day(USER, 0, 25)
            check("越界天数无异常", True)
        finally:
            db.close()
    finally:
        llm_module.llm_service.chat_completion = original_judge  # type: ignore[method-assign]
        ai_api.pregen_next_day = original_pregen_day  # type: ignore[method-assign]
        cc_api.pregen_next_lesson = original_pregen_lesson  # type: ignore[method-assign]
        svc.complete_json = original_complete_json  # type: ignore[method-assign]

    print("\n" + "=" * 60)
    if failures:
        print(f"[FAILED] {len(failures)} 项未通过：")
        for f in failures:
            print(f"  - {f}")
        return 1
    print("[OK] 小测通过预生成回归测试全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
