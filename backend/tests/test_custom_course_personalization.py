"""
自定义课程「课程描述 / 自我身份」注入回归测试（CHG-020）。

在**临时空库**上运行，绝不触碰 backend/exam_agent.db。
LLM 调用被 monkeypatch 成固定输出，并**捕获 system prompt 正文**用于断言注入是否真的生效。

覆盖：
    1. 带描述/身份创建 → 大纲 prompt 含这两个值；详情接口原样回显
    2. 不填（None）/ 只填空白 → 不报错（NOT NULL 列 + 未收敛 None 会 IntegrityError）；prompt 显示「（未提供）」
    3. ★ 渲染后 prompt 中**不得残留** {{占位符}}（render 漏传 key 时会静默泄漏给模型）
    4. regenerate-outline 后两个字段仍在（且仍注入 prompt）
    5. Day1 讲义 prompt 含课程主题 / 课程描述 / 学习者身份；且「只讲今天」的门控约束未被删除

运行：
    cd backend && python tests/test_custom_course_personalization.py
"""

from __future__ import annotations

import os
import re
import sys
import tempfile

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND_DIR)

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, ValueError):
    pass

_TMP = tempfile.mkdtemp(prefix="custom_course_personal_")
_DB = os.path.join(_TMP, "t.db")
os.environ["DATABASE_URL"] = "sqlite:///" + _DB.replace("\\", "/")
os.environ["APP_ENV"] = "production"
os.environ.setdefault("AUTH_SECRET_KEY", "custom-course-test-secret")

from app.core.database import Base, SessionLocal, engine  # noqa: E402
import app.models  # noqa: E402,F401
from app.models.user import User  # noqa: E402
from app.prompts.custom_course_lesson_prompt import LESSON_PROMPT  # noqa: E402
from app.prompts.custom_course_outline_prompt import OUTLINE_PROMPT  # noqa: E402
from app.schemas.custom_course_schema import CourseCreateRequest, MaterialIn  # noqa: E402
from app.services import custom_course_llm  # noqa: E402
from app.services.custom_course_constants import (  # noqa: E402
    DESCRIPTION_MAX_LEN,
    LEARNER_IDENTITY_MAX_LEN,
)
from app.services.custom_course_errors import CustomCourseError  # noqa: E402
from app.services.custom_course_llm import render  # noqa: E402
from app.services.custom_course_service import custom_course_service  # noqa: E402
from app.services.custom_course_validate import validate_create_payload  # noqa: E402
from app.services.security import hash_password  # noqa: E402

USER = "personal_user"
TOTAL_DAYS = 3

DESC = "能独立写 CRUD，不做算法题"
IDENTITY = "在职考生，每天 1 小时，Java 零基础"

FAILURES: list[str] = []
# 捕获每次 LLM 调用的 system prompt
CAPTURED: list[str] = []
# 打桩开关：是否让大纲回填 material_refs（资料地图，段 8 用）
STUB_OPTS = {"inject_refs": True}


def check(label: str, actual, expected) -> None:
    ok = actual == expected
    print(f"{'PASS' if ok else 'FAIL'} | {label}: {actual!r} (期望 {expected!r})")
    if not ok:
        FAILURES.append(label)


def check_true(label: str, condition: bool, hint: str = "") -> None:
    print(f"{'PASS' if condition else 'FAIL'} | {label}{(' — ' + hint) if hint else ''}")
    if not condition:
        FAILURES.append(label)


def outline_payload(prompt: str = "") -> dict:
    """默认返回无 refs 的大纲；若 prompt 里出现块索引锚点则回填 Day1（模拟模型行为）。"""
    days = [
        {
            "day": i,
            "title": f"Day {i} 主题",
            "objectives": [f"目标 {i}"],
            "estimated_minutes": 45,
        }
        for i in range(1, TOTAL_DAYS + 1)
    ]
    if STUB_OPTS["inject_refs"]:
        m = re.search(r"\[(material:\d+:\d+)\]", prompt or "")
        if m:
            days[0]["material_refs"] = [m.group(1)]
    return {
        "title": "测试课程",
        "total_days": TOTAL_DAYS,
        "days": days,
        "assumptions": ["内容由模型生成，可能有错"],
        "follow_up_question": "",
    }


def lesson_payload(day: int) -> dict:
    return {
        "lesson_markdown": (
            f"## 今日目标\n\n完成 Day {day} 目标。\n\n"
            f"## 知识点一：基础\n\nDay {day} 的知识内容。\n\n"
            f"## 动手练习\n\n写一段代码。"
        ),
        "knowledge_points": [f"要点 {day}"],
        "quiz": [
            {
                "question": f"Day {day} 第 {i} 题",
                "options": [
                    {"key": k, "text": f"{k} 选项"} for k in ("A", "B", "C", "D")
                ],
                "answer": ans,
                "explanation": f"因为 {ans}",
            }
            for i, ans in enumerate(("A", "B", "C"), start=1)
        ],
        "quiz_spares": [
            {
                "question": f"备用 Day {day} 第 {i} 题",
                "options": [
                    {"key": k, "text": f"{k} 选项"} for k in ("A", "B", "C", "D")
                ],
                "answer": ans,
                "explanation": f"因为 {ans}",
            }
            for i, ans in enumerate(("A", "B", "C"), start=1)
        ],
    }


def fake_complete_json(system_prompt, user_prompt, temperature=0.3, retries=1):
    """记录 system prompt，并按类型返回大纲或讲义。"""
    CAPTURED.append(system_prompt)
    if "课程讲师" in system_prompt:
        m = re.search(r"第 (\d+) 天", user_prompt)
        return lesson_payload(int(m.group(1)) if m else 1)
    return outline_payload(system_prompt)


def last_prompt() -> str:
    return CAPTURED[-1]


def main() -> int:
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        db.add(
            User(
                id=USER,
                display_name=USER,
                password_hash=hash_password("Test12345"),
                is_active=True,
            )
        )
        db.commit()

        custom_course_llm.complete_json = fake_complete_json  # type: ignore[assignment]

        # ============ 1. 带描述 / 身份创建 ============
        course = custom_course_service.create_course(
            db,
            USER,
            CourseCreateRequest(
                topic="Java 基础",
                target_days=TOTAL_DAYS,
                description=DESC,
                learner_identity=IDENTITY,
            ),
        )
        course_id = course.id
        outline_prompt = last_prompt()
        check_true("1.1 大纲 prompt 含课程描述", DESC in outline_prompt)
        check_true("1.2 大纲 prompt 含学习者身份", IDENTITY in outline_prompt)

        detail = custom_course_service.get_detail(db, USER, course_id)
        check("1.3 详情回显课程描述", detail["description"], DESC)
        check("1.4 详情回显自我身份", detail["learner_identity"], IDENTITY)

        # ============ 3. ★ 渲染后不得残留占位符 ============
        check_true(
            "3.1 大纲 prompt 无残留 {{占位符}}",
            "{{" not in outline_prompt and "}}" not in outline_prompt,
            "render 漏传 key 会静默泄漏给模型",
        )

        # ============ 4. regenerate 后字段仍在 ============
        custom_course_service.regenerate_outline(db, USER, course_id)
        regen_prompt = last_prompt()
        check_true("4.1 重生成 prompt 仍含课程描述", DESC in regen_prompt)
        check_true("4.2 重生成 prompt 仍含自我身份", IDENTITY in regen_prompt)
        detail = custom_course_service.get_detail(db, USER, course_id)
        check("4.3 重生成后详情仍有课程描述", detail["description"], DESC)
        check("4.4 重生成后详情仍有自我身份", detail["learner_identity"], IDENTITY)

        # ============ 2. 不填 / 只填空白 → 不报错、显示「（未提供）」 ============
        course_b = custom_course_service.create_course(
            db, USER, CourseCreateRequest(topic="未填写的课", target_days=TOTAL_DAYS)
        )
        prompt_b = last_prompt()
        check_true("2.1 不填不报错（None 已收敛，未触发 IntegrityError）", True)
        check_true("2.2 未提供时 prompt 标注（未提供）", "（未提供）" in prompt_b)
        detail_b = custom_course_service.get_detail(db, USER, course_b.id)
        check("2.3 未提供时详情为空串", detail_b["description"], "")
        check("2.4 未提供时身份为空串", detail_b["learner_identity"], "")

        # 只填空白 → 与未提供等价
        course_c = custom_course_service.create_course(
            db,
            USER,
            CourseCreateRequest(
                topic="只填空白的课",
                target_days=TOTAL_DAYS,
                description="   ",
                learner_identity="\n  \t ",
            ),
        )
        detail_c = custom_course_service.get_detail(db, USER, course_c.id)
        check("2.5 纯空白被收敛为空串", detail_c["description"], "")
        check("2.6 纯空白身份被收敛为空串", detail_c["learner_identity"], "")

        # ============ 5. 讲义 prompt 注入 + 门控约束仍在 ============
        custom_course_service.confirm(db, USER, course_id)
        custom_course_service.get_or_create_lesson(db, USER, course_id, 1)
        lesson_prompt = last_prompt()
        check_true("5.1 讲义 prompt 含课程主题", "Java 基础" in lesson_prompt)
        check_true("5.2 讲义 prompt 含课程描述", DESC in lesson_prompt)
        check_true("5.3 讲义 prompt 含学习者身份", IDENTITY in lesson_prompt)
        check_true(
            "5.4 讲义 prompt 无残留 {{占位符}}",
            "{{" not in lesson_prompt and "}}" not in lesson_prompt,
        )
        check_true(
            "5.5 讲义 prompt 仍保留「不得展开」门控",
            "不得展开" in lesson_prompt,
            "教学节奏门控（CHANGELOG §5.1 / ADR D17）不得被本次改动削弱",
        )

        # ============ 6. 模板 ⟷ render 映射的直接一致性检查 ============
        # 独立于 service：给全量 key 后模板不应再有未替换的占位符
        check_true(
            "6.1 OUTLINE_PROMPT 全量 key 渲染无残留",
            "{{" not in render(
                OUTLINE_PROMPT,
                {
                    "topic": "t",
                    "level": "beginner",
                    "target_days": 3,
                    "daily_minutes": 45,
                    "description": "d",
                    "learner_identity": "i",
                    "source_mode": "llm",
                    "material_excerpts": "e",
                },
            ),
        )
        check_true(
            "6.2 LESSON_PROMPT 全量 key 渲染无残留",
            "{{" not in render(
                LESSON_PROMPT,
                {
                    "day": 1,
                    "day_title": "t",
                    "objectives": "o",
                    "prev_title": "p",
                    "next_title": "n",
                    "course_topic": "ct",
                    "course_description": "cd",
                    "learner_identity": "li",
                    "source_mode": "llm",
                    "material_excerpts": "e",
                },
            ),
        )

        # ============ 8. 资料地图：大纲注入块索引 + 讲义按图索骥 ============
        material_text = "Day 1 主题 目标 1 的资料原文 ZZZMATERIAL"
        material = MaterialIn(
            name="java.md",
            text=f"## 集合概述\n\n{material_text}\n\n## 泛型\n\n泛型内容。",
        )

        # 8a. 模型回填 material_refs → 讲义走「本天指定参考资料」
        course_m = custom_course_service.create_course(
            db,
            USER,
            CourseCreateRequest(
                topic="集合框架", target_days=TOTAL_DAYS, materials=[material]
            ),
        )
        outline_prompt_m = last_prompt()
        anchor_m = re.search(r"\[(material:\d+:\d+)\]", outline_prompt_m)
        check_true("8.1 大纲 prompt 含块索引锚点", anchor_m is not None, outline_prompt_m[:160])
        check_true("8.2 大纲 prompt 含资料块标题", "集合概述" in outline_prompt_m)
        check_true(
            "8.3 大纲 prompt 含开头节选",
            "【资料开头节选】" in outline_prompt_m and material_text in outline_prompt_m,
        )
        check_true(
            "8.4 大纲 prompt 无残留 {{占位符}}",
            "{{" not in outline_prompt_m and "}}" not in outline_prompt_m,
        )
        days_m = (course_m.outline or {}).get("days") or []
        refs_m = days_m[0].get("material_refs") if days_m else None
        check_true(
            "8.5 大纲 Day1 回填 material_refs",
            bool(refs_m) and refs_m[0] == (anchor_m.group(1) if anchor_m else ""),
            str(refs_m),
        )

        custom_course_service.confirm(db, USER, course_m.id)
        custom_course_service.get_or_create_lesson(db, USER, course_m.id, 1)
        lesson_prompt_m = last_prompt()
        # ★ 断言带换行的标签：模板正文里也出现这两个词（硬性约束 5），裸词无法区分注入与否
        check_true(
            "8.6 讲义注入【本天指定参考资料】段",
            "【本天指定参考资料】\n" in lesson_prompt_m,
        )
        check_true("8.7 讲义含映射块原文", material_text in lesson_prompt_m)
        check_true(
            "8.7b 映射块带锚点标题",
            bool(refs_m) and f"[{refs_m[0]}]" in lesson_prompt_m,
            str(refs_m),
        )

        # 8b. 老课 / 无 refs → BM25 兜底，标注【补充检索资料】
        STUB_OPTS["inject_refs"] = False
        try:
            course_n = custom_course_service.create_course(
                db,
                USER,
                CourseCreateRequest(
                    topic="集合框架二", target_days=TOTAL_DAYS, materials=[material]
                ),
            )
        finally:
            STUB_OPTS["inject_refs"] = True
        days_n = (course_n.outline or {}).get("days") or []
        check_true(
            "8.8 无 refs 大纲缺省空数组",
            bool(days_n) and days_n[0].get("material_refs") == [],
            str(days_n[0].get("material_refs") if days_n else None),
        )
        custom_course_service.confirm(db, USER, course_n.id)
        custom_course_service.get_or_create_lesson(db, USER, course_n.id, 1)
        lesson_prompt_n = last_prompt()
        check_true(
            "8.9 无 refs 走 BM25 补充",
            "【补充检索资料】\n" in lesson_prompt_n
            and "【本天指定参考资料】\n" not in lesson_prompt_n,
            lesson_prompt_n[-200:],
        )
    finally:
        db.close()

    # ============ 7. 长度上限：Pydantic 层 + validator 层双层拦截 ============
    # 7.1 Pydantic 层（正常 HTTP 路径）应直接拒绝超长
    try:
        CourseCreateRequest(
            topic="x", description="a" * (DESCRIPTION_MAX_LEN + 1)
        )
        check_true("7.1 Pydantic 拒绝超长课程描述", False, "未抛校验错误")
    except Exception:
        check_true("7.1 Pydantic 拒绝超长课程描述", True)

    # 7.2 validator 层（绕过 Pydantic 时仍需拦截，且给中文 422）
    class _Stub:
        topic = "x"
        level = None
        target_days = None
        daily_minutes = None
        materials: list = []
        description = "a" * (DESCRIPTION_MAX_LEN + 1)
        learner_identity = ""

    try:
        validate_create_payload(_Stub())
        check_true("7.2 validator 拒绝超长课程描述", False, "未抛 CustomCourseError")
    except CustomCourseError as e:
        check("7.2 validator 拒绝超长课程描述（422）", e.status_code, 422)

    # 7.3 边界：恰好等于上限应放行
    class _StubEdge:
        topic = "x"
        level = None
        target_days = None
        daily_minutes = None
        materials: list = []
        description = "a" * DESCRIPTION_MAX_LEN
        learner_identity = "b" * LEARNER_IDENTITY_MAX_LEN

    try:
        validate_create_payload(_StubEdge())
        check_true("7.3 恰好等于上限放行", True)
    except CustomCourseError as e:
        check_true("7.3 恰好等于上限放行", False, str(e))

    print()
    if FAILURES:
        print(f"❌ {len(FAILURES)} 项失败: {FAILURES}")
        return 1
    print("[OK] 全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
