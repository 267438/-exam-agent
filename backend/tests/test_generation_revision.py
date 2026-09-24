"""
按审查意见修订（Revise）回归测试。

| 部分 | 覆盖 |
|---|---|
| 纯函数 | ``render_revision_instruction``：原文注入、issues 渲染、suggestion 为空不编造、缺 target 跳过、非 dict 条目跳过、issues 全空占位、含 "JSON" 字样、severity 缺省 medium、category 为空时 head 无 ``/category`` 段、review 非 dict 防御 |
| 数据库副本 | ``revise_outline``：修订成功清审查三列 / 未审查 400 / 非 draft 409 / LLM 失败 502 且不落库；``revise_lesson``：修订成功清审查三列 + 重置小测进度（studied_at 保留）+ 重建 chunk / 非 ready 409 / 未审查 400 / 失败 502 不落库；``regenerate_lesson``：当前天成功清审查 + 重置小测（studied_at 保留）/ 非当前天 409 / 非 ready 409 / 失败 502 不落库 / completed 收回 active；``revise_day_content``：pending_review 修订成功（reviewed_at 不变）/ active 修订撤下已物化 chunk / 失败恢复原稿 / day 锁定 409 / 无记录 404 / 未审查 400 |

⚠️ 全程**不调用真实 LLM**（大纲/讲义修订替换 ``custom_course_llm.complete_json`` 模块属性，
Day 修订替换 ``ai_learning_service.complete_json`` 模块级名字——两个桩注入点刻意不同，
前者经模块属性调用、后者在模块顶部 from-import，替换错位置桩不生效），
也**不触碰** backend/exam_agent.db（在副本上跑）。

运行：
    cd backend && python tests/test_generation_revision.py
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import traceback
from datetime import datetime

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND_DIR)

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, ValueError):
    pass

# ==================== 数据库副本准备（须在导入 app.* 数据库模块前设好环境） ====================

SRC_DB = os.path.join(BACKEND_DIR, "exam_agent.db")
HAS_DB = os.path.exists(SRC_DB)
if HAS_DB:
    # 复制真实库到临时目录，所有用例只在副本上跑
    _TMP_DIR = tempfile.mkdtemp(prefix="exam_agent_generation_revision_")
    _TEST_DB = os.path.join(_TMP_DIR, "exam_agent.db")
    shutil.copy2(SRC_DB, _TEST_DB)
    os.environ["DATABASE_URL"] = "sqlite:///" + _TEST_DB.replace("\\", "/")
    os.environ["APP_ENV"] = "production"
    os.environ.setdefault("AUTH_SECRET_KEY", "generation-revision-test-secret")

# 纯函数导入：不依赖数据库，无副本时也可单独跑前半部分
from app.services.generation_revision_prompt import render_revision_instruction  # noqa: E402

if HAS_DB:
    from app.core.database import Base, SessionLocal, engine  # noqa: E402
    from app.core.database import align_public_course_schema  # noqa: E402

    align_public_course_schema()
    from app.models import AiLearningProgress, User  # noqa: E402
    from app.models.ai_learning_generated_day import (  # noqa: E402
        STATUS_ACTIVE,
        STATUS_PENDING_REVIEW,
        AiLearningGeneratedDay,
    )
    from app.models.custom_course import CustomCourse, CustomCourseChunk, CustomCourseLesson  # noqa: E402
    from app.repositories.ai_learning_repository import AiLearningRepository  # noqa: E402
    from app.repositories.custom_course_repository import CustomCourseRepository  # noqa: E402
    from app.services import custom_course_llm  # noqa: E402
    import app.services.ai_learning_service as ai_learning_module  # noqa: E402
    from app.services.ai_learning_service import (  # noqa: E402
        GenerationError,
        ai_learning_service,
    )
    from app.services.custom_course_chunker import chunk_lesson  # noqa: E402
    from app.services.custom_course_errors import CustomCourseError  # noqa: E402
    from app.services.custom_course_service import custom_course_service  # noqa: E402
    from app.services.security import hash_password  # noqa: E402

# ==================== 纯函数用例（原有 4 个） ====================


def test_render_revision_instruction_basic():
    """含原文 + issues 渲染 + 「JSON」字样 + 修订纪律。"""
    payload = {"title": "旧标题", "days": []}
    review = {
        "issues": [
            {"severity": "high", "category": "correctness", "target": "第 2 题",
             "problem": "答案写错", "suggestion": "改为 B"},
            {"severity": "medium", "category": "coverage", "target": "Day 3",
             "problem": "目标未覆盖", "suggestion": ""},
            {"severity": "low", "category": "clarity", "target": "", "problem": "无法定位", "suggestion": ""},
            "不是 dict 的脏条目",
        ]
    }
    text = render_revision_instruction(payload, review)
    assert "旧标题" in text                       # 原文被注入
    assert "第 2 题" in text and "答案写错" in text and "改为 B" in text
    assert "目标未覆盖" in text
    assert "→ 建议：改为 B" in text               # 有建议时给建议
    assert "无法定位" not in text                 # 缺 target 的条目被跳过
    assert "JSON" in text                         # JSON Output 前提
    assert "只输出一个 JSON 对象" in text          # 只输出一个 JSON 对象（json_object 模式硬要求）
    assert "只修改被明确指出的问题点" in text       # 修订纪律


def test_render_revision_instruction_no_issues():
    """issues 全空 → 占位行，不抛异常。"""
    text = render_revision_instruction({"a": 1}, {"issues": []})
    assert "审查未给出可定位的问题" in text


def test_render_revision_instruction_field_defaults():
    """severity 缺省 medium；category 为空时 head 无 ``/category`` 段。"""
    payload = {"a": 1}
    review = {
        "issues": [
            # 缺 severity 字段 → 缺省按 medium 渲染
            {"category": "correctness", "target": "第 1 题", "problem": "表述含糊", "suggestion": ""},
            # category 为空 → head 形如 ``[low] 第 2 题：...``，不含 ``/``
            {"severity": "low", "category": "", "target": "第 2 题", "problem": "缺少解析", "suggestion": ""},
        ]
    }
    text = render_revision_instruction(payload, review)
    assert "[medium" in text                      # severity 缺省为 medium
    assert "[low] " in text                       # category 为空时 head 无 ``/category`` 段
    assert "[low/" not in text                    # 不得出现 ``low/空`` 之类的悬挂分隔符


def test_render_revision_instruction_review_not_dict():
    """review 非 dict 时不抛异常，按空审查处理为占位行。"""
    text = render_revision_instruction({"a": 1}, "不是dict")
    assert "审查未给出可定位的问题" in text        # 非 dict → issues 视为空 → 占位行


# ==================== 数据库副本：桩与造数助手 ====================

if HAS_DB:
    Base.metadata.create_all(bind=engine)

#: 全局失败清单：check() 与 main() 共同写入，退出码据此判定
failures: list[str] = []

#: 预置审查结论（直接写 dict，不走真实审查链路）；target 必须能被修订指令桩断言到
REVIEW_ISSUES = {
    "verdict": "fail",
    "score": 55,
    "summary": "第 2 题答案写错。",
    "issues": [
        {
            "severity": "high",
            "category": "correctness",
            "target": "第 2 题",
            "problem": "答案写错",
            "suggestion": "改为 B",
        }
    ],
}

USER_A = "genrevision_a"

#: 人工审核时刻（Day 用例验证「修订不动 reviewed_at」）
REVIEWED_AT = datetime(2026, 9, 10, 8, 0, 0)

#: 讲义用例的首次学习时刻（验证「重置进度但保留 studied_at」）
STUDIED_AT = datetime(2026, 9, 1, 8, 0, 0)


def check(name: str, condition, expected=None, actual=None) -> None:
    """记录一条断言结果。"""
    if condition:
        print(f"  [PASS] {name}")
    else:
        detail = "" if expected is None else f" 期望={expected!r} 实际={actual!r}"
        print(f"  [FAIL] {name}{detail}")
        failures.append(name)


def set_outline_review(course: "CustomCourse") -> None:
    """把审查结论写到**课程**行的 ``outline_ai_review`` 三列上（列名带 outline_ 前缀）。"""
    course.outline_ai_review = REVIEW_ISSUES
    course.outline_ai_reviewed_at = REVIEWED_AT
    course.outline_ai_review_model = "old-review-model"


def set_lesson_review(row) -> None:
    """把审查结论写到**讲义 / Day** 行的 ``ai_review`` 三列上。"""
    row.ai_review = REVIEW_ISSUES
    row.ai_reviewed_at = REVIEWED_AT
    row.ai_review_model = "old-review-model"


def make_stub_llm(calls: list):
    """构造大纲 / 讲义修订共用桩：按 user_prompt 内容区分，返回对应的修改版生成物。"""

    def fake_complete_json(system, user_prompt, temperature=0.3, retries=1):
        """桩签名与 ``custom_course_llm.complete_json`` 真实签名对齐。"""
        calls.append({"system": system, "user_prompt": user_prompt})
        # 修订指令必须含 JSON 字样（json_object 模式前提）与 issue 的 target
        assert "JSON" in user_prompt, "修订 user_prompt 缺少 JSON 字样"
        assert "第 2 题" in user_prompt, "审查 issue 的 target 未注入修订指令"
        if "lesson_markdown" in user_prompt:
            return revised_lesson_payload()
        return revised_outline_payload()

    return fake_complete_json


def make_boom_stub():
    """构造抛异常桩：模拟主模型调用失败。"""

    def boom(system, user_prompt, temperature=0.3, retries=1, **_kwargs):
        raise RuntimeError("桩模拟 LLM 故障")

    return boom


def regenerated_lesson_payload() -> dict:
    """桩返回的「整单重生成讲义」，与修订版正文刻意不同。"""
    return lesson_payload(answer_of_q2="C", question_prefix="重生成题干", body="整单重生成的正文")


def make_regen_stub(calls: list):
    """整单重生成桩：user_prompt 必须是首次生成口径，不得回喂审查意见。"""

    def fake_complete_json(system, user_prompt, temperature=0.3, retries=1, **_kwargs):
        calls.append({"system": system, "user_prompt": user_prompt})
        assert "请生成第" in user_prompt, "整单重生成应走首次生成 user prompt"
        assert "审查" not in user_prompt, "整单重生成不得回喂审查意见"
        return regenerated_lesson_payload()

    return fake_complete_json


def outline_payload() -> dict:
    """结构合法的原始大纲（target_days=3）。"""
    return {
        "title": "测试课程",
        "total_days": 3,
        "days": [
            {
                "day": i,
                "title": f"Day {i} 主题",
                "objectives": [f"目标 {i}"],
                "estimated_minutes": 45,
            }
            for i in range(1, 4)
        ],
        "assumptions": [],
        "follow_up_question": "",
    }


def revised_outline_payload() -> dict:
    """桩返回的「修订版大纲」：只改标题与 Day 2 标题（模拟只修被指出的点）。"""
    payload = outline_payload()
    payload["title"] = "修订后的课程"
    payload["days"][1]["title"] = "修订后的 Day 2"
    return payload


def lesson_payload(answer_of_q2: str = "A", question_prefix: str = "旧题干", body: str = "旧正文") -> dict:
    """结构合法的讲义三件套（可过 ``normalize_lesson`` 校验）。"""
    return {
        "lesson_markdown": f"## 今日目标\n{body}。",
        "knowledge_points": ["旧要点" if body == "旧正文" else "新要点"],
        "quiz": [
            {
                "question": f"{question_prefix} {i}",
                "options": [{"key": k, "text": f"选项{k}"} for k in "ABCD"],
                "answer": answer_of_q2 if i == 2 else "A",
                "explanation": "解析",
            }
            for i in range(1, 4)
        ],
        "quiz_spares": [
            {
                "question": f"备用 {question_prefix} {i}",
                "options": [{"key": k, "text": f"选项{k}"} for k in "ABCD"],
                "answer": answer_of_q2 if i == 2 else "A",
                "explanation": "解析",
            }
            for i in range(1, 4)
        ],
    }


def revised_lesson_payload() -> dict:
    """桩返回的「修订版讲义」：第 2 题答案改为 B（对应审查意见）。"""
    return lesson_payload(answer_of_q2="B", question_prefix="新题干", body="修订后的新正文")


def generated_content() -> dict:
    """按需生成内容的 ``content_json``（结构对齐归一化后的形状，供造数）。"""
    return {
        "review": [{"title": "速查卡", "content": "要点。"}],
        "knowledge": [
            {"title": f"知识点 {i}", "content": "正文。" * 50, "sub_types": [], "tags": []}
            for i in range(1, 4)
        ],
        "exercise": [{"title": "练习", "content": "任务。"}],
        "strategy": [{"title": "策略", "content": "3 题全对。"}],
    }


def generated_quiz() -> list[dict]:
    """小测题目（含答案与解析，供造数）。"""
    return [
        {
            "question": f"旧题干 {i}",
            "options": [{"key": k, "text": f"选项{k}"} for k in "ABCD"],
            "answer": "A",
            "explanation": "解析",
        }
        for i in range(1, 4)
    ]


def revised_day_payload(day: int) -> dict:
    """桩返回的「修订版 Day 内容」：可过 ``normalize_generated_day`` 硬校验。"""
    kp = {
        "title": "修订后的知识点",
        "content_markdown": "修订后的知识点正文，用于验证按审查意见修订。" * 20,
        "sub_types": ["concept"],
        "tags": ["revision"],
    }
    quiz_item = {
        "question": "修订后的题干 {i}",
        "options": [{"key": k, "text": f"选项{k}"} for k in "ABCD"],
        "answer": "A",
        "explanation": "修订后的解析",
    }
    quiz = []
    for i in range(1, 4):
        item = json.loads(json.dumps(quiz_item, ensure_ascii=False))
        item["question"] = item["question"].format(i=i)
        if i == 2:
            item["answer"] = "B"  # 对应审查意见「第 2 题答案写错，改为 B」
        quiz.append(item)
    return {
        "day": day,
        "topic": "RAG 基础",
        "stage": "阶段二",
        "difficulty": "★★☆",
        "review": [{"title": "修订后的速查卡", "content": "修订后的要点。"}],
        "knowledge": [kp, kp, kp],
        "exercise": [{"title": "练习", "content": "修订后的任务。"}],
        "strategy": [{"title": "策略", "content": "3 题全对。"}],
        "quiz": quiz,
    }


def make_course(db, user_id: str = USER_A, status: str = "draft") -> CustomCourse:
    """插入一门自定义课程（大纲 3 天）。"""
    course = CustomCourse(
        user_id=user_id,
        topic="测试主题",
        title="测试课程",
        level="beginner",
        target_days=3,
        daily_minutes=45,
        description="",
        learner_identity="",
        source_mode="llm",
        status=status,
        outline=outline_payload(),
        assumptions=[],
        follow_up_question="",
        raw_outline_llm="{}",
    )
    db.add(course)
    db.commit()
    db.refresh(course)
    return course


def make_lesson(db, course: CustomCourse, day: int = 1, status: str = "ready") -> CustomCourseLesson:
    """插入一条讲义行（旧内容：旧正文 + 旧题干）。"""
    row = CustomCourseLesson(
        course_id=course.id,
        user_id=course.user_id,
        day=day,
        status=status,
        lesson_markdown="## 今日目标\n旧正文。",
        knowledge_points=["旧要点"],
        quiz=lesson_payload()["quiz"],
        raw_llm_output="{}",
        error_message="",
        generating_started_at=None,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def make_generated_day(
    db,
    user_id: str = USER_A,
    day: int = 5,
    status: str = STATUS_PENDING_REVIEW,
    reviewed_at: datetime | None = None,
) -> AiLearningGeneratedDay:
    """插入一条按需生成记录（旧稿）。"""
    row = AiLearningGeneratedDay(
        user_id=user_id,
        day=day,
        status=status,
        topic="RAG 基础",
        stage="阶段二",
        difficulty="★★☆",
        content_json=generated_content(),
        quiz=generated_quiz(),
        raw_llm_output="{}",
        error_message="",
        reviewed_at=reviewed_at,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def seed_users(db) -> None:
    """建测试账号。"""
    if db.query(User).filter(User.id == USER_A).one_or_none() is None:
        db.add(User(id=USER_A, display_name=USER_A, password_hash=hash_password("pw12345678")))
    db.commit()


def set_ai_passed(db, user_id: str, day_from: int, day_to: int) -> None:
    """把平台学习 [day_from, day_to] 置为满分通过（current_day 推进到 day_to+1）。"""
    for d in range(day_from, day_to + 1):
        row = (
            db.query(AiLearningProgress)
            .filter(AiLearningProgress.user_id == user_id, AiLearningProgress.day == d)
            .first()
        )
        if row is None:
            db.add(
                AiLearningProgress(
                    user_id=user_id,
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
                .filter(AiLearningProgress.user_id == user_id, AiLearningProgress.day == d)
                .first()
            )
        row.quiz_score = 3
        row.quiz_total = 3
        row.quiz_taken = True
    db.commit()


def reset_generated_day(db, user_id: str, day: int) -> None:
    """清掉某天的生成记录与已物化 chunk（用例间互不污染）。"""
    repo = AiLearningRepository(db)
    repo.delete_generated_chunks(user_id, day)
    db.query(AiLearningGeneratedDay).filter(
        AiLearningGeneratedDay.user_id == user_id, AiLearningGeneratedDay.day == day
    ).delete(synchronize_session=False)
    db.commit()
    db.expunge_all()


def snapshot(value):
    """深拷贝 JSON 字段（dict/list），用于修订前后对比。"""
    return json.loads(json.dumps(value, ensure_ascii=False))


# ==================== 数据库副本用例：大纲 ====================


def test_revise_outline_db(db) -> None:
    """大纲修订：成功清三列 / 未审查 400 / 非 draft 409 / LLM 失败 502 不落库。"""
    print("\n--- 大纲修订（revise_outline）---")
    repo = CustomCourseRepository(db)
    calls: list[dict] = []
    original_complete = custom_course_llm.complete_json
    custom_course_llm.complete_json = make_stub_llm(calls)
    try:
        # --- 用例 1：draft + 已审出 issues → 重写大纲并清空审查三列 ---
        course = make_course(db, USER_A, "draft")
        set_outline_review(course)
        db.commit()
        custom_course_service.revise_outline(db, USER_A, course.id)

        db.expire_all()
        row = db.query(CustomCourse).filter(CustomCourse.id == course.id).one()
        check(
            "大纲已被重写为修订版",
            row.outline.get("title") == "修订后的课程"
            and row.outline["days"][1]["title"] == "修订后的 Day 2",
            "修订后的课程 / 修订后的 Day 2",
            (row.outline.get("title"), row.outline["days"][1].get("title")),
        )
        check("课程标题同步更新", row.title == "修订后的课程", "修订后的课程", row.title)
        check("审查结论被清空", (row.outline_ai_review or {}) == {}, {}, row.outline_ai_review)
        check("审查时刻被清空", row.outline_ai_reviewed_at is None, None, row.outline_ai_reviewed_at)
        check("审查模型名被清空", (row.outline_ai_review_model or "") == "", "", row.outline_ai_review_model)
        check(
            "修订指令注入了原文与 issues（桩内已断言 JSON/target）",
            len(calls) == 1 and "测试课程" in calls[0]["user_prompt"],
            1,
            len(calls),
        )

        # --- 用例 2：draft + 无审查结论 → 400 ---
        bare = make_course(db, USER_A, "draft")
        try:
            custom_course_service.revise_outline(db, USER_A, bare.id)
            check("未审查的大纲 → 400", False, 400, "未抛错")
        except CustomCourseError as e:
            check("未审查的大纲 → 400", e.status_code == 400, 400, e.status_code)

        # --- 用例 3：status=active → 409 ---
        active = make_course(db, USER_A, "draft")
        set_outline_review(active)
        active.status = "active"
        db.commit()
        try:
            custom_course_service.revise_outline(db, USER_A, active.id)
            check("非 draft 的大纲 → 409", False, 409, "未抛错")
        except CustomCourseError as e:
            check("非 draft 的大纲 → 409", e.status_code == 409, 409, e.status_code)

        # --- 用例 4：LLM 失败 → 502 且大纲未变 ---
        failing = make_course(db, USER_A, "draft")
        set_outline_review(failing)
        db.commit()
        before_outline = snapshot(failing.outline)
        custom_course_llm.complete_json = make_boom_stub()
        try:
            custom_course_service.revise_outline(db, USER_A, failing.id)
            check("LLM 失败 → 502", False, 502, "未抛错")
        except CustomCourseError as e:
            check("LLM 失败 → 502", e.status_code == 502, 502, e.status_code)
        db.expire_all()
        row = db.query(CustomCourse).filter(CustomCourse.id == failing.id).one()
        check("失败不落库（大纲未变）", snapshot(row.outline) == before_outline)
        check(
            "失败不清审查结论（旧意见仍可重试修订）",
            (row.outline_ai_review or {}).get("verdict") == "fail",
            "fail",
            (row.outline_ai_review or {}).get("verdict"),
        )
    finally:
        custom_course_llm.complete_json = original_complete


# ==================== 数据库副本用例：讲义 ====================


def test_revise_lesson_db(db) -> None:
    """讲义修订：成功清三列 + 重置进度（studied_at 保留）+ 重建 chunk / 409 / 400 / 502。"""
    print("\n--- 讲义修订（revise_lesson）---")
    repo = CustomCourseRepository(db)
    original_complete = custom_course_llm.complete_json

    # --- 用例 5：ready + 已审出 issues + 有进度行 → 重写三件套并重置进度 ---
    course = make_course(db, USER_A, "active")
    lesson = make_lesson(db, course, day=1, status="ready")
    set_lesson_review(lesson)
    db.commit()
    # 进度行：已做题且通过（修订后应被重置，studied_at 保留）
    repo.upsert_progress(
        {
            "user_id": USER_A,
            "course_id": course.id,
            "day": 1,
            "quiz_score": 2,
            "quiz_total": 3,
            "quiz_taken": True,
            "passed": True,
            "answers": [
                {"question_index": 1, "answer": "A"},
                {"question_index": 2, "answer": "B"},
                {"question_index": 3, "answer": "C"},
            ],
            "studied_at": STUDIED_AT,
        }
    )
    # 预置旧讲义 chunk（模拟 ready 时已入库），修订后按 anchor 重建
    repo.upsert_chunks(
        USER_A,
        course.id,
        [
            CustomCourseChunk(
                course_id=course.id,
                user_id=USER_A,
                origin=b["origin"],
                day=b["day"],
                section_type=b["section_type"],
                seq=b["seq"],
                title=b["title"],
                content=b["content"],
                anchor=b["anchor"],
                char_count=len(b["content"]),
            )
            for b in chunk_lesson(1, lesson.lesson_markdown, lesson.quiz)
        ],
    )
    before_lesson = {
        "lesson_markdown": lesson.lesson_markdown,
        "knowledge_points": snapshot(lesson.knowledge_points),
        "quiz": snapshot(lesson.quiz),
    }

    custom_course_llm.complete_json = make_stub_llm([])
    try:
        view = custom_course_service.revise_lesson(db, USER_A, course.id, 1)
    finally:
        custom_course_llm.complete_json = original_complete

    check("学习视图已更新为修订版正文", "修订后的新正文" in view["lesson_markdown"])
    check("学习视图 quiz 仍无答案字段", all("answer" not in q for q in view["quiz"]))

    db.expire_all()
    row = db.query(CustomCourseLesson).filter(CustomCourseLesson.id == lesson.id).one()
    check(
        "讲义三件套已更新（正文 / 知识点 / 第 2 题答案改 B）",
        "修订后的新正文" in row.lesson_markdown
        and row.knowledge_points == ["新要点"]
        and row.quiz[1]["answer"] == "B",
        ("修订后的新正文", ["新要点"], "B"),
        (row.lesson_markdown[:20], row.knowledge_points, row.quiz[1]["answer"]),
    )
    check("讲义审查结论被清空", (row.ai_review or {}) == {}, {}, row.ai_review)
    check("讲义审查时刻被清空", row.ai_reviewed_at is None, None, row.ai_reviewed_at)
    check("讲义审查模型名被清空", (row.ai_review_model or "") == "", "", row.ai_review_model)

    progress = repo.get_progress_day(USER_A, course.id, 1)
    check("进度重置：quiz_taken=False", progress.quiz_taken is False, False, progress.quiz_taken)
    check("进度重置：passed=False", progress.passed is False, False, progress.passed)
    check("进度重置：quiz_score=None", progress.quiz_score is None, None, progress.quiz_score)
    check("进度重置：answers 清空", (progress.answers or []) == [], [], progress.answers)
    check("★ studied_at 保留", progress.studied_at == STUDIED_AT, STUDIED_AT, progress.studied_at)

    chunks = [c for c in repo.list_chunks(USER_A, course.id) if c.day == 1]
    check("讲义 chunk 已重建为 4 张卡（1 知识 + 3 题）", len(chunks) == 4, 4, len(chunks))
    k1 = next((c for c in chunks if c.anchor == "day1:knowledge:1"), None)
    check(
        "知识卡内容已更新（按 anchor upsert）",
        k1 is not None and "修订后的新正文" in k1.content and "旧正文" not in k1.content,
    )
    q2 = next((c for c in chunks if c.anchor == "day1:question:2"), None)
    check(
        "题卡内容已更新且不含旧题干",
        q2 is not None and "新题干 2" in q2.content and "旧题干" not in q2.content,
    )

    # --- 用例 6：讲义 generating → 409 ---
    gen_course = make_course(db, USER_A, "active")
    make_lesson(db, gen_course, day=1, status="generating")
    try:
        custom_course_service.revise_lesson(db, USER_A, gen_course.id, 1)
        check("generating 讲义 → 409", False, 409, "未抛错")
    except CustomCourseError as e:
        check("generating 讲义 → 409", e.status_code == 409, 409, e.status_code)
        check('code = "not_ready"', e.code == "not_ready", "not_ready", e.code)

    # --- 用例 7：ready 但无审查结论 → 400 ---
    bare_course = make_course(db, USER_A, "active")
    make_lesson(db, bare_course, day=1, status="ready")
    try:
        custom_course_service.revise_lesson(db, USER_A, bare_course.id, 1)
        check("未审查的讲义 → 400", False, 400, "未抛错")
    except CustomCourseError as e:
        check("未审查的讲义 → 400", e.status_code == 400, 400, e.status_code)

    # --- 用例 8：LLM 失败 → 502 且讲义行内容不变 ---
    fail_course = make_course(db, USER_A, "active")
    fail_lesson = make_lesson(db, fail_course, day=1, status="ready")
    set_lesson_review(fail_lesson)
    db.commit()
    before = {
        "lesson_markdown": fail_lesson.lesson_markdown,
        "knowledge_points": snapshot(fail_lesson.knowledge_points),
        "quiz": snapshot(fail_lesson.quiz),
    }
    custom_course_llm.complete_json = make_boom_stub()
    try:
        custom_course_service.revise_lesson(db, USER_A, fail_course.id, 1)
        check("讲义 LLM 失败 → 502", False, 502, "未抛错")
    except CustomCourseError as e:
        check("讲义 LLM 失败 → 502", e.status_code == 502, 502, e.status_code)
    finally:
        custom_course_llm.complete_json = original_complete
    db.expire_all()
    row = db.query(CustomCourseLesson).filter(CustomCourseLesson.id == fail_lesson.id).one()
    check(
        "失败不落库（讲义行内容不变）",
        row.lesson_markdown == before["lesson_markdown"]
        and snapshot(row.knowledge_points) == before["knowledge_points"]
        and snapshot(row.quiz) == before["quiz"],
    )
    check(
        "失败不清讲义审查结论",
        (row.ai_review or {}).get("verdict") == "fail",
        "fail",
        (row.ai_review or {}).get("verdict"),
    )


def test_regenerate_lesson_db(db) -> None:
    """整单重生成：当前天成功 / 非当前天 409 / 非 ready 409 / 失败不落库 / completed 收回 active。"""
    print("\n--- 讲义整单重生成（regenerate_lesson）---")
    repo = CustomCourseRepository(db)
    original_complete = custom_course_llm.complete_json
    calls: list[dict] = []

    course = make_course(db, USER_A, "active")
    lesson = make_lesson(db, course, day=1, status="ready")
    set_lesson_review(lesson)
    db.commit()
    # passed 必须为 False：一旦通过 Day 1，current_day 变成 2，就不能重生成本日。
    repo.upsert_progress(
        {
            "user_id": USER_A,
            "course_id": course.id,
            "day": 1,
            "quiz_score": 2,
            "quiz_total": 3,
            "quiz_taken": True,
            "passed": False,
            "answers": [{"question_index": 1, "answer": "A"}],
            "studied_at": STUDIED_AT,
        }
    )

    custom_course_llm.complete_json = make_regen_stub(calls)
    try:
        view = custom_course_service.regenerate_lesson(db, USER_A, course.id, 1)
    finally:
        custom_course_llm.complete_json = original_complete

    check("学习视图已换成重生成正文", "整单重生成的正文" in view["lesson_markdown"])
    check("未回喂审查意见（桩内已断言）", len(calls) == 1, 1, len(calls))

    db.expire_all()
    row = db.query(CustomCourseLesson).filter(CustomCourseLesson.id == lesson.id).one()
    check(
        "讲义三件套已更新",
        "整单重生成的正文" in row.lesson_markdown
        and row.knowledge_points == ["新要点"]
        and row.quiz[1]["answer"] == "C",
    )
    check("审查结论被清空", (row.ai_review or {}) == {}, {}, row.ai_review)
    progress = repo.get_progress_day(USER_A, course.id, 1)
    check("进度重置：quiz_taken=False", progress.quiz_taken is False, False, progress.quiz_taken)
    check("进度重置：passed=False", progress.passed is False, False, progress.passed)
    check("★ studied_at 保留", progress.studied_at == STUDIED_AT, STUDIED_AT, progress.studied_at)

    # --- 非当前天：Day 1 已通过 → current_day=2，不能重生成 Day 1 ---
    later = make_course(db, USER_A, "active")
    make_lesson(db, later, day=1, status="ready")
    repo.upsert_progress(
        {
            "user_id": USER_A,
            "course_id": later.id,
            "day": 1,
            "quiz_score": 2,
            "quiz_total": 3,
            "quiz_taken": True,
            "passed": True,
            "answers": [],
            "studied_at": STUDIED_AT,
        }
    )
    try:
        custom_course_service.regenerate_lesson(db, USER_A, later.id, 1)
        check("非当前天 → 409", False, 409, "未抛错")
    except CustomCourseError as e:
        check("非当前天 → 409", e.status_code == 409, 409, e.status_code)
        check('code = "not_current_day"', e.code == "not_current_day", "not_current_day", e.code)

    # --- generating → 409 ---
    gen_course = make_course(db, USER_A, "active")
    make_lesson(db, gen_course, day=1, status="generating")
    try:
        custom_course_service.regenerate_lesson(db, USER_A, gen_course.id, 1)
        check("generating 讲义 → 409", False, 409, "未抛错")
    except CustomCourseError as e:
        check("generating 讲义 → 409", e.status_code == 409, 409, e.status_code)
        check('code = "not_ready"', e.code == "not_ready", "not_ready", e.code)

    # --- LLM 失败 → 502 且旧稿保留 ---
    fail_course = make_course(db, USER_A, "active")
    fail_lesson = make_lesson(db, fail_course, day=1, status="ready")
    before_md = fail_lesson.lesson_markdown
    custom_course_llm.complete_json = make_boom_stub()
    try:
        custom_course_service.regenerate_lesson(db, USER_A, fail_course.id, 1)
        check("LLM 失败 → 502", False, 502, "未抛错")
    except CustomCourseError as e:
        check("LLM 失败 → 502", e.status_code == 502, 502, e.status_code)
    finally:
        custom_course_llm.complete_json = original_complete
    db.expire_all()
    row = db.query(CustomCourseLesson).filter(CustomCourseLesson.id == fail_lesson.id).one()
    check("失败不落库（旧讲义保留）", row.lesson_markdown == before_md, before_md, row.lesson_markdown)

    # --- completed 课程重生成最后一天 → 收回 active ---
    done = make_course(db, USER_A, "completed")
    make_lesson(db, done, day=3, status="ready")
    custom_course_llm.complete_json = make_regen_stub([])
    try:
        custom_course_service.regenerate_lesson(db, USER_A, done.id, 3)
    finally:
        custom_course_llm.complete_json = original_complete
    db.expire_all()
    done_row = db.query(CustomCourse).filter(CustomCourse.id == done.id).one()
    check("completed 收回 active", done_row.status == "active", "active", done_row.status)


# ==================== 数据库副本用例：Day 内容 ====================


def test_revise_day_db(db) -> None:
    """Day 修订：pending_review 成功（reviewed_at 不变）/ active 撤 chunk / 失败恢复 / 409 / 404 / 400。"""
    print("\n--- Day 内容修订（revise_day_content）---")
    repo = AiLearningRepository(db)
    set_ai_passed(db, USER_A, 1, 4)  # current_day = 5
    check(
        "前置：current_day 推进到 5",
        ai_learning_service.derive_unlock(db, USER_A)[1] == 5,
        5,
        ai_learning_service.derive_unlock(db, USER_A)[1],
    )
    original_complete = ai_learning_module.complete_json
    calls: list[dict] = []

    def day_stub(system, user_prompt, temperature=0.3, retries=1):
        """Day 修订桩：ai_learning_service 顶部 from-import 了 complete_json，
        必须替换该模块级名字（而非 custom_course_llm 上的属性）才生效。"""
        calls.append({"system": system, "user_prompt": user_prompt})
        assert "JSON" in user_prompt, "修订 user_prompt 缺少 JSON 字样"
        assert "第 2 题" in user_prompt, "审查 issue 的 target 未注入修订指令"
        return revised_day_payload(5)

    # --- 用例 9：pending_review + 已审出 issues → 重写内容，人工 reviewed_at 不变 ---
    reset_generated_day(db, USER_A, 5)
    row = make_generated_day(db, USER_A, 5, STATUS_PENDING_REVIEW, reviewed_at=REVIEWED_AT)
    repo.set_generated_review(USER_A, 5, REVIEW_ISSUES, "old-review-model")
    before_content = snapshot(row.content_json)
    before_quiz = snapshot(row.quiz)

    ai_learning_module.complete_json = day_stub
    try:
        result = ai_learning_service.revise_day_content(db, USER_A, 5)
    finally:
        ai_learning_module.complete_json = original_complete

    check(
        "返回 pending_review",
        result == {"day": 5, "status": STATUS_PENDING_REVIEW},
        {"day": 5, "status": STATUS_PENDING_REVIEW},
        result,
    )
    check(
        "修订指令注入了原文与 issues（桩内已断言 JSON/target）",
        len(calls) == 1 and "旧题干" in calls[0]["user_prompt"],
        1,
        len(calls),
    )
    db.expire_all()
    row = repo.get_generated_day(USER_A, 5)
    check(
        "content_json 已更新为修订版（与桩返回一致）",
        row.content_json.get("knowledge", [{}])[0].get("title") == "修订后的知识点"
        and row.quiz[1]["answer"] == "B",
        ("修订后的知识点", "B"),
        (row.content_json.get("knowledge", [{}])[0].get("title"), row.quiz[1]["answer"]),
    )
    check("content_json 不再是旧稿", snapshot(row.content_json) != before_content)
    check("status=pending_review", row.status == STATUS_PENDING_REVIEW, STATUS_PENDING_REVIEW, row.status)
    check("AI 审查结论被清空", (row.ai_review or {}) == {}, {}, row.ai_review)
    check("★ 人工 reviewed_at 不变", row.reviewed_at == REVIEWED_AT, REVIEWED_AT, row.reviewed_at)

    # --- 用例 10：active + 已物化 chunk → 修订后 gen: 卡被撤下 ---
    reset_generated_day(db, USER_A, 5)
    make_generated_day(db, USER_A, 5, STATUS_PENDING_REVIEW)
    repo.set_generated_review(USER_A, 5, REVIEW_ISSUES, "old-review-model")
    ai_learning_service.approve_generated_day(db, USER_A, 5)
    db.expire_all()
    row = repo.get_generated_day(USER_A, 5)
    check(
        "前置：已生效且已物化",
        row.status == STATUS_ACTIVE and len(repo.list_generated_chunks(USER_A, 5)) > 0,
        "active + >0",
        (row.status, len(repo.list_generated_chunks(USER_A, 5))),
    )
    ai_learning_module.complete_json = day_stub
    try:
        result = ai_learning_service.revise_day_content(db, USER_A, 5)
    finally:
        ai_learning_module.complete_json = original_complete
    check("active 修订后回到待审", result["status"] == STATUS_PENDING_REVIEW, STATUS_PENDING_REVIEW, result)
    check(
        "★ 已物化的 gen: 卡被撤下",
        len(repo.list_generated_chunks(USER_A, 5)) == 0,
        0,
        len(repo.list_generated_chunks(USER_A, 5)),
    )
    check(
        "修订后状态为 pending_review",
        repo.get_generated_day(USER_A, 5).status == STATUS_PENDING_REVIEW,
        STATUS_PENDING_REVIEW,
        repo.get_generated_day(USER_A, 5).status,
    )

    # --- 用例 11：LLM 失败 → 原稿恢复到 pending_review ---
    reset_generated_day(db, USER_A, 5)
    row = make_generated_day(db, USER_A, 5, STATUS_PENDING_REVIEW)
    repo.set_generated_review(USER_A, 5, REVIEW_ISSUES, "old-review-model")
    before_content = snapshot(row.content_json)
    before_quiz = snapshot(row.quiz)
    ai_learning_module.complete_json = make_boom_stub()
    try:
        result = ai_learning_service.revise_day_content(db, USER_A, 5)
    finally:
        ai_learning_module.complete_json = original_complete
    check(
        "失败后返回 pending_review（内存副本恢复原稿）",
        result == {"day": 5, "status": STATUS_PENDING_REVIEW},
        {"day": 5, "status": STATUS_PENDING_REVIEW},
        result,
    )
    db.expire_all()
    row = repo.get_generated_day(USER_A, 5)
    check(
        "★ 失败恢复：content_json / quiz 与修订前一致",
        snapshot(row.content_json) == before_content and snapshot(row.quiz) == before_quiz,
    )
    check("恢复后 status=pending_review", row.status == STATUS_PENDING_REVIEW, STATUS_PENDING_REVIEW, row.status)
    check("恢复后旧审查结论已清（需重新审查）", (row.ai_review or {}) == {}, {}, row.ai_review)

    # --- 用例 12：day != current_day → 409；无记录 → 404；无审查结论 → 400 ---
    row9 = make_generated_day(db, USER_A, 9, STATUS_PENDING_REVIEW)
    repo.set_generated_review(USER_A, 9, REVIEW_ISSUES, "old-review-model")
    try:
        ai_learning_service.revise_day_content(db, USER_A, 9)
        check("day != current_day → 409", False, 409, "未抛错")
    except GenerationError as e:
        check(
            "day != current_day → 409",
            e.status_code == 409 and e.code == "day_locked",
            "409/day_locked",
            (e.status_code, e.code),
        )
    db.query(AiLearningGeneratedDay).filter(
        AiLearningGeneratedDay.user_id == USER_A, AiLearningGeneratedDay.day == 9
    ).delete(synchronize_session=False)
    db.commit()
    db.expunge_all()

    try:
        ai_learning_service.revise_day_content(db, USER_A, 6)
        check("无生成记录 → 404", False, 404, "未抛错")
    except GenerationError as e:
        check("无生成记录 → 404", e.status_code == 404, 404, e.status_code)

    row5 = repo.get_generated_day(USER_A, 5)
    check("前置：day5 行存在且无审查结论", row5 is not None and not (row5.ai_review or {}).get("issues"))
    try:
        ai_learning_service.revise_day_content(db, USER_A, 5)
        check("无审查结论 → 400", False, 400, "未抛错")
    except GenerationError as e:
        check("无审查结论 → 400", e.status_code == 400, 400, e.status_code)


# ==================== 入口 ====================


def main() -> int:
    """先跑纯函数用例，再跑数据库副本用例，汇总退出码。"""
    tests = [
        test_render_revision_instruction_basic,
        test_render_revision_instruction_no_issues,
        test_render_revision_instruction_field_defaults,
        test_render_revision_instruction_review_not_dict,
    ]
    for idx, func in enumerate(tests, start=1):
        print(f"{idx}) {func.__name__}")
        try:
            func()
        except AssertionError:
            # 无消息的 assert 失败时打印所在行号，便于直接定位到断言
            frame = traceback.extract_tb(sys.exc_info()[2])[-1]
            print(f"  [FAIL] 断言失败：{os.path.basename(frame.filename)}:{frame.lineno}")
            failures.append(func.__name__)
        except Exception as exc:  # 意外异常：同样记录，不让单点失败中断其余用例
            print(f"  [ERROR] {type(exc).__name__}: {exc}")
            failures.append(func.__name__)

    if HAS_DB:
        db = SessionLocal()
        try:
            seed_users(db)
            test_revise_outline_db(db)
            test_revise_lesson_db(db)
            test_regenerate_lesson_db(db)
            test_revise_day_db(db)
        finally:
            db.close()
    else:
        print("\nSKIP: 数据库副本部分（找不到源 exam_agent.db，仅覆盖纯函数用例）")

    print()
    if failures:
        print(f"失败 {len(failures)} 项：")
        for name in failures:
            print(f"  - {name}")
        return 1
    print("全部通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
