"""
首页「今日待办」聚合服务回归测试（CHG-037）

在**临时空库**上运行，绝不触碰 backend/exam_agent.db。运行：
    cd backend && python tests/test_today_service.py

覆盖：
    1. 新用户（无 progress 行）→ 无 learn_day；platform 事实仍返回 Day1
    2. 平台课 25 天全通过 → completed=True 且**无** learn_day 待办
    3. 到期 vs 未到期 → 仅到期计入 reviews.count
    4. 多用户隔离：A 的私有到期复习卡不进 B 的计数
    5. 自定义课 passed_days >= total_days（且 total>0）→ completed=True 且无 course_lesson 待办
    6. total_days=0 空大纲 → completed=False（防 0>=0 误判）
    7. total=5 仅过 1~4 → completed=False（防 current_day>=total_days 误判）
    8. draft / generating / failed 课程 → 无 course_lesson 待办
    9. active 课讲义无行 → not_generated；有 ready 行 → ready
   10. ★ 只读定点：讲义 ready 时调用聚合**不得**写入 custom_course_progress.studied_at
   11. ★ 只读面：聚合不得写 users.seeded_at，也不得增删任何表的行
"""

from __future__ import annotations

import os
import sys

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND_DIR)

# Windows 控制台 GBK：强制 UTF-8，避免打印中文失败导致测试假故障
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, ValueError):
    pass

# ---- 必须在 import app.* 之前把 DATABASE_URL 指向临时空库 ----
from tests.business_fixture import configure_database, prepare_database, reset_database
configure_database()

from datetime import date, datetime, timedelta

from app.core.database import Base, SessionLocal, engine  # noqa: E402
from app.models.ai_learning import (  # noqa: E402
    PUBLIC_OWNER,
    AiLearningChunk,
    AiLearningProgress,
    AiLearningReview,
    AiLearningSeed,
)
from app.models.custom_course import (  # noqa: E402
    CustomCourse,
    CustomCourseLesson,
    CustomCourseProgress,
)
from app.models.custom_course_recall import CustomCourseRecall  # noqa: E402
from app.models.llm_usage_event import LlmUsageEvent  # noqa: E402
from app.models.user import User  # noqa: E402
from app.models.wrong_question import WrongQuestion  # noqa: E402
from app.services.custom_course_constants import (  # noqa: E402
    LESSON_READY,
    STATUS_ACTIVE,
    STATUS_COMPLETED,
    STATUS_DRAFT,
    STATUS_FAILED,
    STATUS_GENERATING,
)
from app.services.review_service import review_service  # noqa: E402
from app.services.today_service import today_service  # noqa: E402

USER_A = "today_a"
USER_B = "today_b"

TOTAL_DAYS = 25

FAILURES: list[str] = []


def check(name: str, condition: bool, detail: object = "") -> None:
    """记录一条断言结果。"""
    print(f"{'PASS' if condition else 'FAIL'} | {name}{'' if condition else f'  → {detail}'}")
    if not condition:
        FAILURES.append(name)


def reset_db() -> None:
    """清空并重建全部表，让每个场景从确定状态出发。"""
    reset_database(engine)
    prepare_database(engine)


def make_user(db, uid: str) -> User:
    """建一个可用账号。"""
    user = User(id=uid, display_name=uid, password_hash="not-used", is_active=True)
    db.add(user)
    db.flush()
    return user


def add_public_chunk(db, day: int, anchor: str) -> AiLearningChunk:
    """插入一条平台公共课知识块（让某天「有内容」）。"""
    chunk = AiLearningChunk(
        owner_user_id=PUBLIC_OWNER,
        origin="course",
        day=day,
        section_type="knowledge",
        seq=1,
        title=f"Day {day} 知识点",
        content="平台公共课程内容",
        anchor=anchor,
    )
    db.add(chunk)
    db.flush()
    return chunk


def add_route_chunk(db, slug: str, rows: list[tuple[int, str, str]]) -> AiLearningChunk:
    """插入路线表块（Markdown 表格），让某天有 topic。rows: (day, stage, topic)。

    天数单元格必须写成 ``Day N``——``get_day_route`` 用 ``DAY_RANGE`` 解析，
    缺 ``Day`` 前缀的行会被整行跳过。
    """
    lines = ["| 阶段 | 天数 | 主题 | 难度 |", "|---|---|---|---|"]
    lines += [f"| {stage} | Day {day} | {topic} | ★☆☆ |" for day, stage, topic in rows]
    chunk = AiLearningChunk(
        owner_user_id=PUBLIC_OWNER,
        origin="course",
        course_slug=slug,
        day=1,
        section_type="route",
        seq=1,
        title="路线表",
        content="\n".join(lines),
        anchor=f"route:{slug}",
    )
    db.add(chunk)
    db.flush()
    return chunk


def add_exercise_chunk(db, slug: str, day: int, title: str) -> AiLearningChunk:
    """插入某天的练习目标块（首页一句话摘要的来源）。"""
    chunk = AiLearningChunk(
        owner_user_id=PUBLIC_OWNER,
        origin="course",
        course_slug=slug,
        day=day,
        section_type="exercise",
        seq=9,
        title=title,
        content="练习正文",
        anchor=f"course:{slug}:d{day}:exercise",
    )
    db.add(chunk)
    db.flush()
    return chunk


def add_question_chunk(db, slug: str, day: int, seq: int) -> AiLearningChunk:
    """插入一道小测题块（首页题量的来源）。"""
    chunk = AiLearningChunk(
        owner_user_id=PUBLIC_OWNER,
        origin="course",
        course_slug=slug,
        day=day,
        section_type="question",
        seq=seq,
        title=f"第 {seq} 题",
        content="题干",
        anchor=f"course:{slug}:d{day}:q{seq}",
    )
    db.add(chunk)
    db.flush()
    return chunk


def add_private_chunk(db, uid: str, day: int, anchor: str) -> AiLearningChunk:
    """插入一条某用户的私有知识块。"""
    chunk = AiLearningChunk(
        owner_user_id=uid,
        origin="user",
        day=day,
        section_type="knowledge",
        seq=1,
        title=f"{uid} 的私有卡",
        content="私有内容",
        anchor=anchor,
    )
    db.add(chunk)
    db.flush()
    return chunk


def add_review(db, uid: str, chunk_id: int, due_date: str) -> AiLearningReview:
    """插入一条待复习调度行。"""
    review = AiLearningReview(
        user_id=uid,
        chunk_id=chunk_id,
        due_date=due_date,
        interval_days=1,
        review_count=0,
        status="pending",
        is_weak=False,
    )
    db.add(review)
    db.flush()
    return review


def add_passed_day(db, uid: str, day: int) -> None:
    """记一天为「小测满分通过」（平台课门控的唯一依据）。"""
    db.add(
        AiLearningProgress(
            user_id=uid,
            day=day,
            study_date="",
            quiz_score=3,
            quiz_total=3,
            quiz_taken=True,
        )
    )
    db.flush()


def add_course(db, uid: str, status: str, total_days: int, title: str = "测试课程") -> CustomCourse:
    """建一门自定义课程（直接落库，不走 LLM）。"""
    days = [
        {
            "day": i,
            "title": f"Day {i}",
            "objectives": [f"目标 {i}"],
            "estimated_minutes": 45,
        }
        for i in range(1, total_days + 1)
    ]
    course = CustomCourse(
        user_id=uid,
        topic="测试主题",
        title=title,
        level="beginner",
        source_mode="llm",
        status=status,
        outline={"title": title, "total_days": total_days, "days": days},
    )
    db.add(course)
    db.flush()
    return course


def add_course_passed_day(db, uid: str, course_id: int, day: int) -> None:
    """记自定义课某天为已通过。"""
    db.add(
        CustomCourseProgress(
            user_id=uid,
            course_id=course_id,
            day=day,
            quiz_score=3,
            quiz_total=3,
            quiz_taken=True,
            passed=True,
            answers=[],
        )
    )
    db.flush()


def add_course_lesson(db, uid: str, course_id: int, day: int, status: str) -> None:
    """插入一行讲义（内容留空，本测试只关心 status）。"""
    db.add(
        CustomCourseLesson(
            user_id=uid,
            course_id=course_id,
            day=day,
            status=status,
            lesson_markdown="",
            knowledge_points=[],
            quiz=[],
        )
    )
    db.flush()


def todos_of(result: dict, kind: str) -> list[dict]:
    """取某类待办项。"""
    return [t for t in result["todos"] if t["kind"] == kind]


def snapshot(db) -> dict:
    """关键表行数 + 播种标记快照（只读性证明用）。"""
    models = (
        AiLearningChunk,
        AiLearningProgress,
        AiLearningReview,
        AiLearningSeed,
        CustomCourse,
        CustomCourseLesson,
        CustomCourseProgress,
        CustomCourseRecall,
        WrongQuestion,
        LlmUsageEvent,
        User,
    )
    snap = {m.__tablename__: db.query(m).count() for m in models}
    snap["seeded"] = sorted(
        (u.id, u.seeded_at.isoformat() if u.seeded_at else "")
        for u in db.query(User).all()
    )
    return snap


# ==================== 场景 ====================

def case_new_user(db) -> None:
    """新用户：无 progress 行；平台课事实仍正确，但待办不再塞 learn_day。"""
    reset_db()
    uid = USER_A
    make_user(db, uid)
    add_public_chunk(db, 1, "course:d1:k1")
    db.commit()

    seed_before = db.query(AiLearningSeed).count()
    progress_before = db.query(AiLearningProgress).count()
    result = today_service.get_today(db, uid)
    db.expire_all()

    check("新用户 platform.current_day=1", result["platform"]["current_day"] == 1, result["platform"])
    check("新用户 platform.max_unlocked_day=0", result["platform"]["max_unlocked_day"] == 0)
    check("新用户 platform.total_days=25", result["platform"]["total_days"] == TOTAL_DAYS)
    check("新用户 platform.completed=False", result["platform"]["completed"] is False)
    check(
        "新用户当前天内容状态=active（公共课有内容）",
        result["platform"]["generation_status"] == "active",
        result["platform"]["generation_status"],
    )
    check("新用户无到期复习", result["reviews"]["count"] == 0, result["reviews"])
    check("新用户无 learn_day 待办（平台课已降为旁路）", not todos_of(result, "learn_day"), result["todos"])
    check("新用户无 course_lesson 待办", not todos_of(result, "course_lesson"))
    check("新用户无 review_due 待办", not todos_of(result, "review_due"))
    check("新用户待办为空", result["todos"] == [], result["todos"])
    check("新用户未写 ai_learning_seed", db.query(AiLearningSeed).count() == seed_before)
    check("新用户未写 ai_learning_progress", db.query(AiLearningProgress).count() == progress_before)
    check("as_of 为本地日期", result["as_of"] == date.today().isoformat(), result["as_of"])


def case_platform_completed(db) -> None:
    """平台课 25 天全通过 → completed=True 且不再产生 learn_day 待办。"""
    reset_db()
    uid = USER_A
    make_user(db, uid)
    for day in range(1, TOTAL_DAYS + 1):
        add_passed_day(db, uid, day)
    db.commit()

    result = today_service.get_today(db, uid)

    check("全通过时 platform.completed=True", result["platform"]["completed"] is True, result["platform"])
    check("全通过时 max_unlocked_day=25", result["platform"]["max_unlocked_day"] == TOTAL_DAYS)
    check("全通过时 current_day=25", result["platform"]["current_day"] == TOTAL_DAYS)
    check(
        "全通过时不再查内容状态（留空）",
        result["platform"]["generation_status"] == "",
        result["platform"]["generation_status"],
    )
    check("全通过时无 learn_day 待办", not todos_of(result, "learn_day"), result["todos"])


def case_review_due_boundary(db) -> None:
    """只有 due_date <= 今天且 status=pending 的卡计入。"""
    reset_db()
    uid = USER_A
    make_user(db, uid)
    chunk_today = add_public_chunk(db, 1, "course:d1:k1")
    chunk_future = add_public_chunk(db, 1, "course:d1:k2")
    chunk_past = add_public_chunk(db, 1, "course:d1:k3")
    today = date.today()
    add_review(db, uid, chunk_today.id, today.isoformat())
    add_review(db, uid, chunk_future.id, (today + timedelta(days=1)).isoformat())
    add_review(db, uid, chunk_past.id, (today - timedelta(days=3)).isoformat())
    db.commit()

    result = today_service.get_today(db, uid)

    check("到期卡计 2 张（今天 + 逾期）", result["reviews"]["count"] == 2, result["reviews"])
    check("最长逾期 3 天", result["reviews"]["max_overdue_days"] == 3, result["reviews"])
    review_todos = todos_of(result, "review_due")
    check("有 review_due 待办", len(review_todos) == 1, result["todos"])
    check("review_due 张数与汇总一致", review_todos and review_todos[0]["count"] == 2, review_todos)
    check(
        "review_due 优先级为 40（排在自建课之后）",
        review_todos and review_todos[0]["priority"] == 40,
        review_todos,
    )
    check(
        "待办已按 priority 升序",
        [t["priority"] for t in result["todos"]] == sorted(t["priority"] for t in result["todos"]),
        result["todos"],
    )


def case_review_isolation(db) -> None:
    """A 的私有到期复习卡不得进入 B 的计数。"""
    reset_db()
    make_user(db, USER_A)
    make_user(db, USER_B)
    public = add_public_chunk(db, 1, "course:d1:k1")
    private_a = add_private_chunk(db, USER_A, 1, "user:today_a:m1")
    today = date.today().isoformat()
    add_review(db, USER_A, public.id, today)
    add_review(db, USER_A, private_a.id, today)
    # B 也挂一条自己的（同一张公共卡），用于证明计数按属主隔离而非按卡去重
    add_review(db, USER_B, public.id, today)
    db.commit()

    result_a = today_service.get_today(db, USER_A)
    result_b = today_service.get_today(db, USER_B)

    check("A 看到公共卡 + 自己的私有卡 = 2", result_a["reviews"]["count"] == 2, result_a["reviews"])
    check(
        "B 只看到自己的 1 张（A 的私有到期卡不泄漏）",
        result_b["reviews"]["count"] == 1,
        result_b["reviews"],
    )


def case_course_completed(db) -> None:
    """自定义课全部通过 → completed=True 且无 course_lesson 待办。"""
    reset_db()
    uid = USER_A
    make_user(db, uid)
    course = add_course(db, uid, STATUS_ACTIVE, 3)
    for day in (1, 2, 3):
        add_course_passed_day(db, uid, course.id, day)
    db.commit()

    result = today_service.get_today(db, uid)
    row = next(c for c in result["courses"] if c["course_id"] == course.id)

    check("全通过课程 completed=True", row["completed"] is True, row)
    check("全通过课程 passed_days=3", row["passed_days"] == 3, row)
    check("全通过课程 lesson_status 留空", row["lesson_status"] == "", row)
    check("全通过课程无 course_lesson 待办", not todos_of(result, "course_lesson"), result["todos"])

    # status=completed 亦然
    course.status = STATUS_COMPLETED
    db.commit()
    result2 = today_service.get_today(db, uid)
    row2 = next(c for c in result2["courses"] if c["course_id"] == course.id)
    check("status=completed 时 completed=True", row2["completed"] is True, row2)


def case_course_empty_outline(db) -> None:
    """total_days=0（空大纲）不得被判成已完成（防 0>=0 误判）。"""
    reset_db()
    uid = USER_A
    make_user(db, uid)
    course = add_course(db, uid, STATUS_ACTIVE, 0)
    db.commit()

    result = today_service.get_today(db, uid)
    row = next(c for c in result["courses"] if c["course_id"] == course.id)

    check("空大纲 total_days=0", row["total_days"] == 0, row)
    check("空大纲 completed=False（未被 0>=0 误判）", row["completed"] is False, row)


def case_course_last_day_pending(db) -> None:
    """total=5 只过 1~4 时 current_day=5 但**未完成**（防 current_day>=total_days 误判）。"""
    reset_db()
    uid = USER_A
    make_user(db, uid)
    course = add_course(db, uid, STATUS_ACTIVE, 5)
    for day in (1, 2, 3, 4):
        add_course_passed_day(db, uid, course.id, day)
    add_course_lesson(db, uid, course.id, 5, LESSON_READY)
    db.commit()

    result = today_service.get_today(db, uid)
    row = next(c for c in result["courses"] if c["course_id"] == course.id)

    check("过 4/5 天时 current_day=5", row["current_day"] == 5, row)
    check("过 4/5 天时 completed=False", row["completed"] is False, row)
    lessons = todos_of(result, "course_lesson")
    check("过 4/5 天时仍有 course_lesson 待办", len(lessons) == 1, result["todos"])
    check("course_lesson 指向 Day 5", lessons and lessons[0]["day"] == 5, lessons)
    check("过 4/5 天时无 learn_day", not todos_of(result, "learn_day"), result["todos"])
    check(
        "course_lesson 优先级为 10（自建课排最前）",
        lessons and lessons[0]["priority"] == 10,
        lessons,
    )


def case_course_status_filter(db) -> None:
    """draft / generating / failed 课程不进待办。"""
    reset_db()
    uid = USER_A
    make_user(db, uid)
    add_course(db, uid, STATUS_DRAFT, 3, "草稿课")
    add_course(db, uid, STATUS_GENERATING, 3, "生成中课")
    add_course(db, uid, STATUS_FAILED, 3, "失败课")
    db.commit()

    result = today_service.get_today(db, uid)

    check("三门非 active 课程都进 courses 列表", len(result["courses"]) == 3, result["courses"])
    check("非 active 课程无 course_lesson 待办", not todos_of(result, "course_lesson"), result["todos"])
    check(
        "非 active 课程 lesson_status 留空",
        all(c["lesson_status"] == "" for c in result["courses"]),
        result["courses"],
    )


def case_course_lesson_status(db) -> None:
    """active 课：无讲义行 → not_generated；有 ready 行 → ready。"""
    reset_db()
    uid = USER_A
    make_user(db, uid)
    course_no_lesson = add_course(db, uid, STATUS_ACTIVE, 3, "缺讲义课")
    course_ready = add_course(db, uid, STATUS_ACTIVE, 3, "有讲义课")
    add_course_lesson(db, uid, course_ready.id, 1, LESSON_READY)
    db.commit()

    result = today_service.get_today(db, uid)
    rows = {c["title"]: c for c in result["courses"]}

    check(
        "无讲义行 → lesson_status=not_generated",
        rows["缺讲义课"]["lesson_status"] == "not_generated",
        rows["缺讲义课"],
    )
    check(
        "讲义 ready → lesson_status=ready",
        rows["有讲义课"]["lesson_status"] == "ready",
        rows["有讲义课"],
    )
    check("两门 active 课都产生待办", len(todos_of(result, "course_lesson")) == 2, result["todos"])


def case_readonly(db) -> None:
    """★ 只读定点：讲义 ready 时聚合不得写 studied_at，也不得写 seeded_at。"""
    reset_db()
    uid = USER_A
    make_user(db, uid)
    course = add_course(db, uid, STATUS_ACTIVE, 3)
    add_course_lesson(db, uid, course.id, 1, LESSON_READY)
    db.commit()

    before = snapshot(db)
    progress_before = db.query(CustomCourseProgress).count()

    result = today_service.get_today(db, uid)

    db.expire_all()
    after = snapshot(db)

    check(
        "★ 讲义 ready 时未写入 custom_course_progress（studied_at 未被写）",
        db.query(CustomCourseProgress).count() == progress_before,
        f"before={progress_before} after={db.query(CustomCourseProgress).count()}",
    )
    check("★ 调用前后 users.seeded_at 不变（未挂 ensure_seeded）", before["seeded"] == after["seeded"],
          f"{before['seeded']} → {after['seeded']}")
    check("★ 调用前后关键表行数不变", before == after, {k: (before[k], after[k]) for k in before if before[k] != after[k]})
    check("聚合仍正常返回待办", len(result["todos"]) >= 1, result["todos"])


def case_started_java(db) -> None:
    """只有 java-basics 进度行时产出一条 learn_day，且不播种。"""
    reset_db()
    uid = USER_A
    make_user(db, uid)
    db.add(
        AiLearningProgress(
            user_id=uid,
            course_slug="java-basics",
            day=1,
            study_date="",
        )
    )
    db.commit()
    seed_before = db.query(AiLearningSeed).count()
    progress_before = db.query(AiLearningProgress).count()

    result = today_service.get_today(db, uid)
    db.expire_all()

    lessons = todos_of(result, "learn_day")
    check("已开始 Java 产出一条 learn_day", len(lessons) == 1, result["todos"])
    check("learn_day slug=java-basics", lessons and lessons[0]["course_slug"] == "java-basics", lessons)
    check("learn_day 指向 Day 1", lessons and lessons[0]["day"] == 1, lessons)
    check("未开始的 Agent 课不进待办", len(lessons) == 1, lessons)
    check("public_courses 含 java-basics",
          any(c["course_slug"] == "java-basics" for c in result["public_courses"]),
          result["public_courses"])
    check("调用后 seed 行数不变", db.query(AiLearningSeed).count() == seed_before)
    check("调用后 progress 行数不变", db.query(AiLearningProgress).count() == progress_before)


def case_lesson_brief(db) -> None:
    """★ 今日这一讲摘要：公开课取 topic/练习目标/题量，自建课取大纲标题/首条目标/题量。"""
    reset_db()
    uid = USER_A
    make_user(db, uid)
    slug = "java-basics"
    db.add(
        AiLearningProgress(
            user_id=uid,
            course_slug=slug,
            day=1,
            study_date="",
        )
    )
    add_route_chunk(db, slug, [(1, "工具调用", "Function Calling")])
    add_exercise_chunk(db, slug, 1, "练习目标：把 Day 3 Mock 替换为真实工具调用协议")
    for seq in (1, 2, 3):
        add_question_chunk(db, slug, 1, seq)
    course = add_course(db, uid, STATUS_ACTIVE, 3)
    add_course_lesson(db, uid, course.id, 1, LESSON_READY)
    db.commit()

    before = snapshot(db)
    result = today_service.get_today(db, uid)
    db.expire_all()
    after = snapshot(db)

    public = [t for t in todos_of(result, "learn_day") if t.get("course_slug") == slug]
    check("公开课待办带出 lesson_title", public and public[0]["lesson_title"] == "Function Calling", public)
    check(
        "公开课摘要去掉「练习目标：」前缀",
        public and public[0]["lesson_summary"] == "把 Day 3 Mock 替换为真实工具调用协议",
        public,
    )
    check("公开课题量=3", public and public[0]["quiz_question_count"] == 3, public)

    custom = [t for t in todos_of(result, "course_lesson") if t.get("course_id") == course.id]
    check("自建课待办带出大纲当日标题", custom and custom[0]["lesson_title"] == "Day 1", custom)
    check("自建课摘要取大纲首条目标", custom and custom[0]["lesson_summary"] == "目标 1", custom)
    check("自建课题量取讲义 quiz 长度", custom and custom[0]["quiz_question_count"] == 0, custom)
    check(
        "★ 新增取数仍严格只读",
        before == after,
        {k: (before[k], after[k]) for k in before if before[k] != after[k]},
    )


def case_java_completed(db) -> None:
    """Java 满分通过到 ceiling 后不再产出 learn_day。"""
    reset_db()
    uid = USER_A
    make_user(db, uid)
    for day in range(1, 13):
        db.add(
            AiLearningProgress(
                user_id=uid,
                course_slug="java-basics",
                day=day,
                study_date="",
                quiz_score=3,
                quiz_total=3,
                quiz_taken=True,
            )
        )
    db.commit()

    result = today_service.get_today(db, uid)
    java_todos = [
        t for t in todos_of(result, "learn_day") if t.get("course_slug") == "java-basics"
    ]
    java_fact = next(
        (c for c in result["public_courses"] if c["course_slug"] == "java-basics"),
        None,
    )
    check("学完的 Java 不进 learn_day", java_todos == [], result["todos"])
    check("public_courses 仍返回已学完的 Java", java_fact is not None and java_fact["completed"] is True, java_fact)


def case_continue_order(db) -> None:
    """已开始公开课与进行中自建课按 touched_at 从新到旧排。"""
    reset_db()
    uid = USER_A
    make_user(db, uid)
    db.add(
        AiLearningProgress(
            user_id=uid,
            course_slug="java-basics",
            day=1,
            study_date="",
        )
    )
    course = add_course(db, uid, STATUS_ACTIVE, 3, "较新的自建课")
    db.commit()
    db.query(AiLearningProgress).filter(
        AiLearningProgress.user_id == uid,
        AiLearningProgress.course_slug == "java-basics",
    ).update({AiLearningProgress.updated_at: datetime(2020, 1, 1)})
    db.query(CustomCourse).filter(CustomCourse.id == course.id).update(
        {CustomCourse.updated_at: datetime(2026, 1, 1)}
    )
    db.commit()

    result = today_service.get_today(db, uid)
    continue_items = [
        t for t in result["todos"] if t["kind"] in ("learn_day", "course_lesson")
    ]
    check("两条继续学习待办", len(continue_items) == 2, result["todos"])
    check(
        "较新的自建课排在前面",
        continue_items and continue_items[0]["kind"] == "course_lesson",
        continue_items,
    )
    check(
        "priority 从 10 递增",
        [t["priority"] for t in continue_items] == [10, 11],
        continue_items,
    )


def case_wrong_due(db) -> None:
    """学习错题到期才进待办；行测与空日期不进；聚合不写错题。"""
    reset_db()
    uid = USER_A
    make_user(db, uid)
    today = date.today().isoformat()
    tomorrow = (date.today() + timedelta(days=1)).isoformat()

    def add_wrong(module: str, next_review: str | None, mastery: int = 0) -> None:
        db.add(
            WrongQuestion(
                user_id=uid,
                question="题",
                user_answer="a",
                correct_answer="b",
                module=module,
                next_review_date=next_review,
                mastery_level=mastery,
            )
        )

    add_wrong("自定义课程", tomorrow)
    add_wrong("自定义课程", today)
    add_wrong("行测", today)
    add_wrong("自定义课程", None)
    add_wrong("自定义课程", today, mastery=2)
    db.commit()
    before = db.query(WrongQuestion).count()

    result = today_service.get_today(db, uid)
    db.expire_all()
    wrongs = todos_of(result, "wrong_due")
    _, total = review_service.list_due_wrong(db, uid, today)

    check("当天不包含明天的错题，只计 1 条", wrongs and wrongs[0]["count"] == 1, result["todos"])
    check("wrong_due 优先级 30", wrongs and wrongs[0]["priority"] == 30, wrongs)
    check("列表与计数同口径", total == 1, total)
    check("聚合不新增错题行", db.query(WrongQuestion).count() == before)


def case_recall_due(db) -> None:
    """今天到期的答对题产出 recall_due；明天的不产出；聚合不改行。"""
    reset_db()
    uid = USER_A
    make_user(db, uid)
    today = date.today().isoformat()
    tomorrow = (date.today() + timedelta(days=1)).isoformat()

    finished = add_course(db, uid, STATUS_COMPLETED, 3, "已完成的课")
    active = add_course(db, uid, STATUS_ACTIVE, 3, "进行中的课")
    later = add_course(db, uid, STATUS_ACTIVE, 3, "明天才到期")

    def add_recall(course_id: int, due: str, index: int, status: str = "pending") -> None:
        db.add(
            CustomCourseRecall(
                user_id=uid,
                course_id=course_id,
                day=1,
                question_index=index,
                question=f"题 {index}",
                answer="A",
                due_date=due,
                interval_days=7,
                status=status,
            )
        )

    add_recall(finished.id, today, 1)
    add_recall(finished.id, today, 2)
    add_recall(active.id, today, 1)
    add_recall(active.id, today, 2, status="done")
    add_recall(later.id, tomorrow, 1)
    db.add(
        WrongQuestion(
            user_id=uid,
            question="错题",
            user_answer="a",
            correct_answer="b",
            module="自定义课程",
            next_review_date=today,
            mastery_level=0,
        )
    )
    db.commit()

    before = [
        (row.id, row.due_date, row.status, row.interval_days)
        for row in db.query(CustomCourseRecall).order_by(CustomCourseRecall.id).all()
    ]
    result = today_service.get_today(db, uid)
    db.expire_all()
    after = [
        (row.id, row.due_date, row.status, row.interval_days)
        for row in db.query(CustomCourseRecall).order_by(CustomCourseRecall.id).all()
    ]
    recalls = todos_of(result, "recall_due")
    kinds = [item["kind"] for item in result["todos"]]

    check("到期两门课各一条 recall_due", len(recalls) == 2, recalls)
    check(
        "按 course_id 升序",
        [item["course_id"] for item in recalls] == sorted(item["course_id"] for item in recalls),
        recalls,
    )
    check("已完成的课也产出，条数为 2", recalls and recalls[0]["course_id"] == finished.id and recalls[0]["count"] == 2, recalls)
    check("进行中的课不计 done 行", recalls and recalls[1]["count"] == 1, recalls)
    check("recall_due 优先级 35", recalls and all(item["priority"] == 35 for item in recalls), recalls)
    check("文案所需课名来自课程", recalls and recalls[0]["course_title"] == "已完成的课", recalls)
    check("明天到期的课不产出", all(item["course_id"] != later.id for item in recalls), recalls)
    check("排在 wrong_due 之后", "wrong_due" in kinds and kinds.index("wrong_due") < kinds.index("recall_due"), kinds)
    check("待办不含题目快照", all("question" not in item and "answer" not in item for item in recalls))
    check("聚合前后行数与到期日不变", before == after, {"before": before, "after": after})
    check("已完成的课不进继续学习", all(item.get("course_id") != finished.id for item in todos_of(result, "course_lesson")))


def main() -> int:
    """跑全部场景。"""
    print("=" * 72)
    print("今日待办聚合服务回归测试（CHG-037）— 运行在临时空库")
    print("UUID 隔离 PostgreSQL 测试库（合成数据）")
    print("=" * 72)

    db = SessionLocal()
    try:
        for case in (
            case_new_user,
            case_platform_completed,
            case_review_due_boundary,
            case_review_isolation,
            case_course_completed,
            case_course_empty_outline,
            case_course_last_day_pending,
            case_course_status_filter,
            case_course_lesson_status,
            case_readonly,
            case_started_java,
            case_lesson_brief,
            case_java_completed,
            case_continue_order,
            case_wrong_due,
            case_recall_due,
        ):
            # End the previous case's read transaction before the fixture admin
            # truncates tables. PostgreSQL keeps read locks until transaction end.
            db.rollback()
            db.expire_all()
            print(f"\n--- {case.__name__}: {case.__doc__ or ''} ---")
            case(db)
    finally:
        db.close()

    print("\n" + "=" * 72)
    if FAILURES:
        print(f"FAILED：{len(FAILURES)} 项未通过")
        for name in FAILURES:
            print(f"  - {name}")
        return 1
    print("ALL PASS：今日待办聚合服务全部断言通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
